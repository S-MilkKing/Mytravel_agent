"""验证实际规划入口与 Langfuse SDK。以 --cloud 参数运行时仅上报合成请求。"""

import asyncio
import json
import sys
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.agents import langgraph_prompts as prompts
from app.agents.langgraph_trip_planner import LangGraphTripPlanner
from app.api.routes import verified_trip
from app.config import get_settings
from app.services import trip_observability

PRIVATE = "SYNTHETIC_PRIVATE_FIELD"
DATE = "2030-01-01"
REQUEST = {
    "city": "合成城市", "start_date": DATE, "end_date": DATE, "travel_days": 1,
    "transportation": "步行", "accommodation": "酒店", "include_final_night": True,
    "free_text_input": PRIVATE,
}
TOOL_COUNTS = {
    "myagent.mcp.maps_text_search": 5, "myagent.mcp.maps_search_detail": 5,
    "myagent.mcp.maps_around_search": 1, "myagent.mcp.maps_weather": 1,
}


class SyntheticMCP:
    def __init__(self, weather_failure=None):
        self.weather_failure = weather_failure

    async def call_tool(self, name, args):
        await asyncio.sleep(0.005)
        if name == "maps_weather":
            if self.weather_failure == "blocked":
                value = {"error": PRIVATE + ": 10020"}
            elif self.weather_failure == "empty":
                value = {"forecasts": []}
            else:
                value = {"forecasts": [{"date": DATE, "dayweather": "晴"}]}
        elif name == "maps_search_detail":
            identifier = args["id"]
            location = "113.123456,23.123456" if identifier != "p2" else "113.126,23.125"
            value = {"id": identifier, "name": PRIVATE + identifier, "location": location,
                     "type": "旅游景点;公园" if identifier == "p1" else "购物服务;市场"}
        else:
            ids = (["hotel-near"] if name == "maps_around_search" else {
                "景点": ["p1", "p2"], "社区市集": ["p2"], "酒店": [],
                "餐厅": ["food1", "food2"], "早餐店": ["food1", "food2"],
            }[args["keywords"]])
            value = {"pois": [{"id": identifier} for identifier in ids]}
        return SimpleNamespace(isError=False, content=[SimpleNamespace(text=json.dumps(value))])


def model_response(request):
    messages = json.loads(request.content)["messages"]
    content = {
        prompts.HOTEL_AGENT_PROMPT: '{"酒店":"酒店"}',
        prompts.DINING_AGENT_PROMPT: '{"餐厅":"餐厅","早餐":"早餐店"}',
        prompts.ATTRACTION_AGENT_PROMPT: '{"景点":"景点","偏好词":["社区市集"]}',
        prompts.STAY_AGENT_PROMPT: '{"酒店":"酒店","餐厅":"餐厅","早餐":"早餐店"}',
        prompts.PLANNER_AGENT_PROMPT: '{"days":[[0,1]]}',
        prompts.WEATHER_AGENT_PROMPT: PRIVATE,
        prompts.TRIP_ADVICE_PROMPT: PRIVATE,
    }[messages[0]["content"]]
    return httpx.Response(200, json={
        "id": "synthetic", "model": "myagent-synthetic-model",
        "object": "chat.completion", "created": 1,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                     "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20,
                  "prompt_tokens_details": {"cached_tokens": 2},
                  "completion_tokens_details": {"reasoning_tokens": 3}},
    })


def create_planner(http_client, weather_failure=None):
    llm = ChatOpenAI(model="myagent-synthetic-model", api_key="synthetic",
                     base_url="https://synthetic.invalid/v1", http_client=http_client)
    with patch.object(get_settings(), "amap_api_key", "synthetic"):
        planner = LangGraphTripPlanner(llm=llm)

    @asynccontextmanager
    async def session():
        yield SyntheticMCP(weather_failure)

    planner.query_tools._client = session
    planner.amap.poi_fields = lambda ids: {}
    planner.amap._get = lambda *args, **kwargs: {"route": {"paths": [{
        "distance": "450", "duration": "360", "steps": [{"polyline": "113.123456,23.123456;113.126,23.125"}],
    }]}}
    return planner


def run_request(planner, *, soft=True):
    app = FastAPI()
    app.include_router(verified_trip.router)
    payload = REQUEST if soft else {**REQUEST, "free_text_input": ""}
    with TestClient(app) as client:
        response = client.post("/verified", json=payload)
    response.raise_for_status()
    return [json.loads(line) for line in response.text.splitlines()]


def group_spans(spans):
    by_trace = {}
    for span in spans:
        by_trace.setdefault(span.context.trace_id, []).append(span)
    return by_trace


class TripObservabilityTest(unittest.TestCase):
    def setUp(self):
        proxy = patch.dict('os.environ', {'NO_PROXY': '*'})
        proxy.start()
        self.addCleanup(proxy.stop)
        exporter = InMemorySpanExporter()
        self.exporter = exporter
        transport = httpx.MockTransport(model_response)
        self.http_client = httpx.Client(transport=transport)
        self.addCleanup(self.http_client.close)
        client = Langfuse(public_key=uuid4().hex, secret_key="synthetic",
                          base_url="https://synthetic.invalid", tracer_provider=TracerProvider(),
                          span_exporter=exporter)
        self.client = client
        self.addCleanup(client.shutdown)

    def test_default_off_and_stream_parity(self):
        planner = create_planner(self.http_client)
        with patch.object(verified_trip, "get_trip_planner_agent", return_value=planner):
            with patch.object(get_settings(), "langfuse_enabled", False):
                baseline = run_request(planner)
            self.assertEqual(self.exporter.get_finished_spans(), ())
            with patch.object(trip_observability, "get_trace_client", return_value=self.client):
                traced = run_request(planner)
        self.assertEqual(traced[-1], baseline[-1])
        self.assertCountEqual(traced[:-1], baseline[:-1])
        self.client.flush()
        spans = self.exporter.get_finished_spans()
        names = Counter(span.name for span in spans)
        root, = [span for span in spans if span.parent is None]
        self.assertEqual(root.name, "myagent.trip.verified")
        self.assertEqual(json.loads(root.attributes["langfuse.observation.metadata.status"]), "ok")
        self.assertEqual(len(group_spans(spans)), 1)
        self.assertEqual(len(spans), 41)
        for role in ("hotel", "dining"):
            self.assertEqual(names["myagent.graph." + role], 1)
            self.assertEqual(names["myagent.llm." + role + "_keywords"], 1)
        self.assertNotIn("myagent.graph.stay", names)
        self.assertEqual(names["myagent.graph.hotel_backfill"], 1)
        self.assertEqual(names["myagent.web.walk_day"], 1)
        self.assertEqual(names["myagent.mcp.session.open"], 7)
        for name, count in TOOL_COUNTS.items():
            self.assertEqual(names[name], count, name)
        self.assertEqual(sum(names[name] for name in names if name.startswith("myagent.llm.")), 6)
        by_id = {span.context.span_id: span for span in spans}
        for span in spans:
            attrs = span.attributes
            exported = str(dict(attrs))
            for excluded in (PRIVATE, "113.123456", "synthetic.invalid", "合成城市"):
                self.assertNotIn(excluded, exported)
            self.assertFalse(span.events)
            if span.name.startswith("myagent.llm."):
                usage = json.loads(attrs["langfuse.observation.usage_details"])
                self.assertEqual(usage, {"input": 10, "input_cached_tokens": 2,
                                         "output": 5, "output_reasoning_tokens": 3, "total": 20})
                self.assertTrue(by_id[span.parent.span_id].name.startswith("myagent.graph."))
            if span.name in TOOL_COUNTS:
                self.assertGreater(span.end_time, span.start_time)
                self.assertTrue(by_id[span.parent.span_id].name.startswith("myagent.mcp.session."))

    def test_concurrent_traces_and_weather_degradation(self):
        planner = create_planner(self.http_client, weather_failure="blocked")
        with patch.object(verified_trip, "get_trip_planner_agent", return_value=planner), \
                patch.object(trip_observability, "get_trace_client", return_value=self.client):
            with ThreadPoolExecutor(2) as executor:
                pending = [executor.submit(run_request, planner, soft=soft) for soft in (True, False)]
                self.assertTrue(all("plan" in future.result()[-1] for future in pending))
        self.client.flush()
        traces = group_spans(self.exporter.get_finished_spans())
        self.assertEqual(len(traces), 2)
        text_search_counts = []
        for spans in traces.values():
            root, = [span for span in spans if span.parent is None]
            attrs = root.attributes
            self.assertEqual(json.loads(attrs["langfuse.observation.metadata.status"]), "degraded")
            weather = [span for span in spans if span.name == "myagent.mcp.maps_weather"]
            self.assertEqual(len(weather), 3)
            weather = weather[-1]
            self.assertEqual(json.loads(weather.attributes["langfuse.observation.metadata.status"]), "blocked")
            self.assertFalse(any(span.name == "myagent.llm.weather_summary" for span in spans))
            text_search_counts.append(sum(span.name == "myagent.mcp.maps_text_search" for span in spans))
        self.assertCountEqual(text_search_counts, [4, 5])

    def test_sdk_start_failure_preserves_the_plan(self):
        planner = create_planner(self.http_client)
        with patch.object(verified_trip, "get_trip_planner_agent", return_value=planner), \
                patch.object(trip_observability, "get_trace_client", return_value=self.client), \
                patch.object(self.client, "start_observation", side_effect=RuntimeError(PRIVATE)):
            result = run_request(planner)
        self.assertIn("plan", result[-1])
        self.client.flush()
        self.assertEqual(self.exporter.get_finished_spans(), ())

    def test_stream_error_still_uses_ndjson(self):
        with patch.object(verified_trip, "get_trip_planner_agent", side_effect=RuntimeError(PRIVATE)), \
                patch.object(trip_observability, "get_trace_client", return_value=self.client):
            result = run_request(None)
        self.assertEqual(set(result[0]), {"error"})
        self.client.flush()
        root, = self.exporter.get_finished_spans()
        self.assertEqual(json.loads(root.attributes["langfuse.observation.metadata.status"]), "error")
        self.assertNotIn(PRIVATE, str(root.attributes))


def cloud_smoke():
    from time import monotonic, sleep

    client = trip_observability.get_trace_client()
    if client is None:
        raise SystemExit("请配置测试项目并通过进程环境打开 LANGFUSE_ENABLED。")
    trace_ids = []
    start_observation = client.start_observation

    def capture(**kwargs):
        span = start_observation(**kwargs)
        if kwargs["name"] == "myagent.trip.verified":
            trace_ids.append(span.trace_id)
        return span

    try:
        with httpx.Client(transport=httpx.MockTransport(model_response)) as http_client:
            planner = create_planner(http_client)
            with patch.object(verified_trip, "get_trip_planner_agent", return_value=planner), \
                    patch.object(client, "start_observation", side_effect=capture):
                for soft in (False, True):
                    assert "plan" in run_request(planner, soft=soft)[-1]
        client.flush()
        for trace_id, soft in zip(trace_ids, (False, True), strict=True):
            print(json.dumps({"looking_up_trace_id": trace_id, "soft_preference": soft}), flush=True)
            observations = []
            deadline = monotonic() + 30
            expected = 41 if soft else 38
            while monotonic() < deadline:
                observations = [
                    item for page in client.iter_observation_pages(
                        trace_id=trace_id, fields="basic,io,metadata,model,usage,metrics", limit=100, max_items=100,
                    ) for item in page.data
                ]
                if len(observations) >= expected:
                    break
                sleep(2)
            counts = Counter(item.name for item in observations)
            assert counts["myagent.trip.verified"] == 1, counts
            assert sum(count for name, count in counts.items() if name.startswith("myagent.llm.")) == 6, counts
            expected_tools = dict(TOOL_COUNTS)
            if not soft:
                expected_tools["myagent.mcp.maps_text_search"] -= 1
            for tool, count in expected_tools.items():
                assert counts[tool] == count, counts
            generations = [item for item in observations if item.name.startswith("myagent.llm.")]
            root, = [item for item in observations if item.name == "myagent.trip.verified"]
            assert root.parent_observation_id is None
            by_id = {item.id: item for item in observations}
            assert all(item.parent_observation_id in by_id for item in observations if item.id != root.id)
            for item in observations:
                assert item.input in (None, "null") and item.output in (None, "null"), item.name
                assert PRIVATE not in str(item.metadata), item.name
                if item.name in {"myagent.graph.visits", "myagent.graph.hotel", "myagent.graph.dining",
                                 "myagent.graph.weather", "myagent.graph.planner"}:
                    assert item.type.upper() == "AGENT" and item.parent_observation_id == root.id
                if item.name in expected_tools:
                    assert item.type.upper() == "TOOL"
                    assert by_id[item.parent_observation_id].name.startswith("myagent.mcp.session.")
            assert all(item.end_time > item.start_time for item in observations if item.name in expected_tools)
            for item in generations:
                assert item.type.upper() == "GENERATION" and item.model == "myagent-synthetic-model"
                assert by_id[item.parent_observation_id].type.upper() == "AGENT"
                expected_usage = {"input": 10, "input_cached_tokens": 2,
                                  "output": 5, "output_reasoning_tokens": 3, "total": 20}
                assert {key: item.usage_details.get(key) for key in expected_usage} == expected_usage
            mcp_ms = {
                name: round(sum((item.end_time - item.start_time).total_seconds() * 1000
                                for item in observations if item.name == name), 2)
                for name in expected_tools
            }
            base_url = get_settings().langfuse_base_url.rstrip("/")
            print(json.dumps({"trace_id": trace_id,
                              "trace_url": f"{base_url}/project/{root.project_id}/traces/{trace_id}",
                              "soft_preference": soft,
                              "model_calls": len(generations), "total_tokens": 120,
                              "mcp_calls": expected_tools, "mcp_tool_duration_ms": mcp_ms},
                             ensure_ascii=False))
    finally:
        trip_observability.shutdown_tracing()


if __name__ == "__main__":
    if sys.argv[1:] == ["--cloud"]:
        cloud_smoke()
    else:
        unittest.main()
