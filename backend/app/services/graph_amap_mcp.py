"""无状态的高德 MCP 工具适配器。每次独立查询自行打开并关闭 stdio 连接。"""
import asyncio
import logging
import re

log = logging.getLogger(__name__)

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


class GraphAmapMCP:
    def __init__(self, key):
        self.key = key

    def _client(self):
        return amap_session(amap_command(), {"AMAP_MAPS_API_KEY": self.key})

    @staticmethod
    async def _call(client, name, args):
        raw = await client.call_tool(name, args)
        data = decode_tool_result(raw)
        if not isinstance(data, dict) or data.get("error"):
            # 只记录已知格式的高德状态码，避免输出可能含凭据的 URL。
            detail = str(data.get("error", "")) if isinstance(data, dict) else ""
            code = re.search(r": ([A-Z_]{3,50}|[0-9]{5})$", detail)
            status = code[1] if code else ""
            log.warning("%s 查询失败（%s）", name, status or "未提供状态码")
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
            async with asyncio.timeout(60), self._client() as client:
                # 在 stdio 上下文内处理业务错误，避免退出时被包装成 ExceptionGroup。
                try:
                    result = await self._call(client, tool, arguments)
                    for poi in result.get("pois", [])[:limit]:
                        if not poi.get("id"):
                            continue
                        try:
                            detail = await self._call(client, "maps_search_detail", {"id": poi["id"]})
                        except AmapAccessBlocked:
                            raise
                        except (ValueError, RuntimeError):
                            continue
                        if detail.get("id") == poi["id"] and detail.get("location"):
                            rows.append(detail)
                except AmapAccessBlocked as exc:
                    blocked = exc
            if blocked:
                raise AmapAccessBlocked(str(blocked), rows)
            return rows
        return run_stdio(search())

    def forecast(self, city):
        async def query():
            async with asyncio.timeout(35), self._client() as client:
                data = await self._call(client, "maps_weather", {"city": city})
                return data.get("forecasts", [])
        return run_stdio(query())
