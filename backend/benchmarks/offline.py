"""合成响应仅用于验证调度、各策略分支与计量。"""
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

from app.agents import langgraph_prompts as prompts


class OfflineModel:
    model_name = "offline-fixture"

    def invoke(self, messages):
        prompt = messages[0].content
        if prompt == prompts.ATTRACTION_AGENT_PROMPT:
            content = {"景点": "常规", "偏好词": ["扩展甲", "扩展乙"]}
        elif prompt in (prompts.HOTEL_AGENT_PROMPT, prompts.DINING_AGENT_PROMPT, prompts.STAY_AGENT_PROMPT):
            content = {"酒店": "酒店", "餐厅": "餐厅", "早餐": "早餐"}
        elif prompt == prompts.PLANNER_AGENT_PROMPT:
            content = {"days": [[2*i, 2*i+1] for i in range(self.days)]}
        else:
            content = "合成建议"
        return SimpleNamespace(content=json.dumps(content, ensure_ascii=False),
                               usage_metadata={"input_tokens": 12, "output_tokens": 8,
                                               "total_tokens": 20})


class OfflineMap:
    """保留 GraphAmapMCP 的会话、查询和结果解码路径。"""

    @asynccontextmanager
    async def session(self):
        yield self

    async def call_tool(self, name, args):
        if name == "maps_weather":
            data = {"forecasts": [{"date": day} for day in self.dates]}
        elif name == "maps_search_detail":
            key = args["id"]
            category = "商务住宅;住宅区" if key == "住宅" else key.split("-")[0]
            data = {"id": key, "name": "模拟" + key, "type": category,
                    "location": f"113.{100 + sum(map(ord, key)) % 20},23.1"}
        elif name == "maps_around_search":
            data = {"pois": [{"id": "住宿-1"}]}
        else:
            term = args["keywords"]
            keys = {
                "酒店": [],
                "扩展甲": ["住宅", "常规-0", "市集-1"],
                "扩展乙": ["街巷-1", "公园-1", "街巷-2"],
            }.get(term, [f"{term}-{i}" for i in range(10)])
            data = {"pois": [{"id": key} for key in keys]}
        return SimpleNamespace(isError=False, content=[SimpleNamespace(text=json.dumps(data))])

    def poi_fields(self, ids):
        return {}

    def _get(self, url, **params):
        return {"route": {"paths": [{"distance": "300", "duration": "240",
                                     "steps": [{"polyline": "113.1,23.1;113.2,23.1"}]}]}}
