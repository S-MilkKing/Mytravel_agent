"""新版行程使用的高德 Web API 客户端。"""

import logging
from typing import Any, Callable

import httpx
from contextlib import nullcontext

from .amap_control import current
from .graph_amap_mcp import _BLOCKED_CODES

log = logging.getLogger(__name__)


class AmapClient:
    """Return source data; do not ask a model to reconstruct POI coordinates."""

    def __init__(self, key: str, http_get: Callable[..., Any] = httpx.get):
        if not key:
            raise ValueError("请在 backend/.env 中配置 AMAP_API_KEY")
        self.key = key
        self.http_get = http_get

    def _get(self, url: str, **params: Any) -> dict:
        run = current.get()
        with run.web(url.endswith("/detail")) if run else nullcontext():
            response = self.http_get(url, params={"key": self.key, **params}, timeout=10)
        response.raise_for_status()
        data = response.json()
        if str(data.get("status")) != "1":
            code = str(data.get("infocode", ""))
            if run and code in _BLOCKED_CODES:
                run.log("web_error", code=code)
                run.block(code)
            raise RuntimeError("高德接口失败")
        return data

    def search_pois(self, city: str, keywords: str, limit: int = 20) -> list[dict]:
        """Search real POIs inside a city with the AMap Web Service API."""
        data = self._get(
            "https://restapi.amap.com/v5/place/text",
            keywords=keywords,
            region=city,
            city_limit="true",
            page_size=min(max(limit, 1), 25),
        )
        return [poi for poi in data.get("pois", []) if isinstance(poi, dict)]

    def poi_fields(self, ids):
        result = {}
        for index in range(0, len(ids), 10):
            batch = ids[index:index + 10]
            try:
                data = self._get("https://restapi.amap.com/v5/place/detail",
                                 id="|".join(batch), show_fields="business,photos")
                for poi in data.get("pois") or []:
                    if isinstance(poi, dict) and poi.get("id") in batch:
                        result[poi["id"]] = poi
            except (httpx.HTTPError, ValueError, RuntimeError) as exc:
                log.warning("高德地点补充信息暂不可用（%s）", type(exc).__name__)
        return result

    def forecast(self, city: str) -> list[dict]:
        """Resolve a city adcode, then obtain the available short forecast."""
        district_data = self._get(
            "https://restapi.amap.com/v3/config/district",
            keywords=city,
            subdistrict=0,
        )
        districts = district_data.get("districts") or []
        if not districts or not districts[0].get("adcode"):
            raise ValueError(f"未找到城市 {city} 的 adcode")
        weather_data = self._get(
            "https://restapi.amap.com/v3/weather/weatherInfo",
            city=districts[0]["adcode"],
            extensions="all",
        )
        forecasts = weather_data.get("forecasts") or []
        return forecasts[0].get("casts", []) if forecasts else []
