"""无状态的高德 MCP 工具适配器。每次独立查询自行打开并关闭 stdio 连接。"""
import asyncio
import logging
import re
from time import monotonic

from .amap_control import BudgetExceeded, QueryRun, RATE, current, target
from .poi_candidates import valid_pois
from contextlib import AsyncExitStack, asynccontextmanager

log = logging.getLogger(__name__)

from .trip_observability import observe, record
from .amap_stdio import amap_command, amap_session, decode_tool_result, run_stdio


# 这些状态表明立即补查通常仍会失败。仅保留公开状态码，避免记录 URL 或凭据。
_BLOCKED_CODES = {
    "10001", "10002", "10003", "10004", "10005", "10006", "10007", "10008", "10009",
    "10010", "10013", "10014", "10019", "10020", "10021", "10022",
    "INVALID_USER_KEY", "SERVICE_NOT_AVAILABLE", "DAILY_QUERY_OVER_LIMIT", "ACCESS_TOO_FREQUENT",
    "INVALID_USER_IP", "INVALID_USER_DOMAIN", "INVALID_USER_SIGNATURE",
    "INVALID_USER_SCODE", "USERKEY_PLAT_NOMATCH", "IP_QUERY_OVER_LIMIT",
    "USER_KEY_RECYCLED", "QPS_HAS_EXCEEDED_THE_LIMIT", "USER_DAILY_QUERY_OVER_LIMIT",
    "CQPS_HAS_EXCEEDED_THE_LIMIT", "CKQPS_HAS_EXCEEDED_THE_LIMIT", "CUQPS_HAS_EXCEEDED_THE_LIMIT",
}


class AmapAccessBlocked(RuntimeError):
    """高德凭据、白名单或调用配额阻止本次继续查询。"""

    def __init__(self, code, partial_pois=()):
        super().__init__(code)
        self.partial_pois = list(partial_pois)

    @property
    def reason(self):
        if str(self) == "budget":
            return "本地高德请求预算已用完"
        if str(self) in RATE:
            return "高德访问频率受限"
        return "高德访问受限"


class GraphAmapMCP:
    def __init__(self, key):
        self.key = key

    def _client(self):
        return amap_session(amap_command(), {"AMAP_MAPS_API_KEY": self.key})

    @asynccontextmanager
    async def _session(self):
        async with AsyncExitStack() as stack:
            with observe("mcp.session.open"):
                client = await stack.enter_async_context(self._client())
            yield client

    @staticmethod
    async def _call(client, name, args):
        run = current.get() or QueryRun()
        for attempt in range(3):
            try:
                async with run.permit(name) as wait:
                    return await GraphAmapMCP._attempt(client, name, args, run, wait)
            except BudgetExceeded as exc:
                run.log("denied", code=str(exc))
                raise AmapAccessBlocked(str(exc)) from exc
            except AmapAccessBlocked as exc:
                run.block(str(exc))
                if str(exc) not in RATE or attempt == 2 or not run.governed:
                    raise
                await asyncio.sleep(0.5 * 2**attempt)

    @staticmethod
    async def _attempt(client, name, args, run, wait):
        with observe("mcp." + name, "tool"):
            start = monotonic()
            status = "unknown"
            try:
                data = await GraphAmapMCP._request(client, name, args)
                status = "ok"
            except AmapAccessBlocked as exc:
                status = str(exc) if str(exc) in _BLOCKED_CODES else "unknown"
                record(status="blocked")
                raise
            finally:
                run.log(name, code=status, wait_ms=wait, upstream_ms=round((monotonic()-start)*1000, 2))
            if name in {"maps_text_search", "maps_around_search"}:
                count = len(data["pois"]) if isinstance(data.get("pois"), list) else 0
            elif name == "maps_weather":
                count = len(data["forecasts"]) if isinstance(data.get("forecasts"), list) else 0
            else:
                count = int(bool(data.get("id") and data.get("location")))
            record(result_count=count, status="ok" if count else "empty")
            return data

    @staticmethod
    async def _request(client, name, args):
        raw = await client.call_tool(name, args)
        data = decode_tool_result(raw)
        if not isinstance(data, dict) or data.get("error"):
            # 只记录已知格式的高德状态码，避免输出可能含凭据的 URL。
            detail = str(data.get("error", "")) if isinstance(data, dict) else ""
            code = re.search(r": ([A-Z_]{3,50}|[0-9]{5})$", detail)
            status = code[1] if code else ""
            log.warning("%s 查询失败（%s）", name, status if status in _BLOCKED_CODES else "unknown")
            if status in _BLOCKED_CODES:
                raise AmapAccessBlocked(status)
            raise RuntimeError("高德 MCP 查询失败")
        return data

    def search_pois(self, city, keywords, limit=12):
        return self._find_pois("maps_text_search", {"city": city, "keywords": keywords, "citylimit": "true"}, limit)

    def search_nearby(self, location, keywords, limit=12):
        return self._find_pois("maps_around_search", {
            "location": f"{location.longitude},{location.latitude}", "radius": "5000", "keywords": keywords
        }, limit)

    def _find_pois(self, tool, arguments, limit):
        async def search():
            rows = []
            blocked = None
            async with asyncio.timeout(60), self._session() as client:
                # 在 stdio 上下文内处理业务错误，避免退出时被包装成 ExceptionGroup。
                try:
                    result = await self._call(client, tool, arguments)
                    run = current.get()
                    needed = target.get() if run and run.governed and tool == "maps_text_search" else None
                    for poi in result.get("pois", [])[:limit]:
                        if not poi.get("id"):
                            continue
                        try:
                            async def fetch(identifier=poi["id"]):
                                return await self._call(client, "maps_search_detail", {"id": identifier})
                            detail = await run.detail(poi["id"], fetch) if run else await fetch()
                        except AmapAccessBlocked:
                            raise
                        except (ValueError, RuntimeError):
                            continue
                        if detail.get("id") == poi["id"] and detail.get("location"):
                            rows.append(detail)
                            # 在同一搜索会话中补足有效地点，不重复发起关键词查询。
                            if needed and len(valid_pois(rows)) >= needed:
                                break
                except AmapAccessBlocked as exc:
                    blocked = exc
            if blocked:
                raise AmapAccessBlocked(str(blocked), rows)
            return rows
        with observe("mcp.session.poi"):
            try:
                rows = run_stdio(search())
            except AmapAccessBlocked as exc:
                record(status="blocked", result_count=len(exc.partial_pois))
                raise
            record(result_count=len(rows), status="ok" if rows else "empty")
            return rows

    def forecast(self, city):
        async def query():
            async with asyncio.timeout(35), self._session() as client:
                data = await self._call(client, "maps_weather", {"city": city})
                return data.get("forecasts", [])
        with observe("mcp.session.weather"):
            forecasts = run_stdio(query())
            record(result_count=len(forecasts) if isinstance(forecasts, list) else 0,
                   status="ok" if forecasts else "empty")
            return forecasts
