"""从 backend 运行 python -m benchmarks.run，默认离线。"""
import argparse
import json
import os
import subprocess
import socket
from collections import Counter
from hashlib import sha256
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.agents.langgraph_trip_planner import LangGraphTripPlanner
from app.api.routes import verified_trip
from app.config import get_settings
from app.models.schemas import TripRequest
from app.services import trip_observability as obs
from app.services.amap_control import Budget, Gate, QueryRun, shared_gate
from fastapi.encoders import jsonable_encoder
from .offline import OfflineMap, OfflineModel
from .scoring import evaluate, inspect_plan, write_json

BASE = Path(__file__).resolve().parents[1]
SHANGHAI = timezone(timedelta(hours=8))


def request_for(case, day):
    values = {k: v for k, v in case.items() if k not in {"evaluation", "id", "start_offset_days"}}
    if set(values) - TripRequest.model_fields.keys():
        raise ValueError("存在未知请求字段")
    start = day + timedelta(days=case.get("start_offset_days", 0))
    end = start + timedelta(days=case["travel_days"]-1)
    return TripRequest(**values, start_date=start.isoformat(), end_date=end.isoformat())


STAGE5 = ("beijing-culture-1d", "shenzhen-coast-1d", "shanghai-city-2d",
          "chongqing-low-walking-2d", "xian-heritage-3d", "shanghai-architecture-walk-3d")


def variants(experiment, index, repeat):
    if experiment == "smoke":
        return ["split"]
    if experiment == "governance":
        from itertools import permutations
        return list(tuple(permutations(("baseline", "managed", "split")))[(index+repeat-1) % 6])
    if experiment == "performance":
        return ["serial", "parallel"] if (index+repeat)%2 else ["parallel", "serial"]
    # C 采集各来源的原始候选，B 复用该快照，重跑顺序合并及下游决策。
    return ["A", "C", "B"] if (index+repeat)%2 else ["C", "B", "A"]


def schedule(experiment, cases, rounds):
    for repeat in range(1, rounds + 1):
        for index, case in enumerate(cases):
            yield repeat, case, variants(experiment, index, repeat)


class BenchPlanner(LangGraphTripPlanner):
    def _select(self, state):
        # 仅冻结实验数据集的决策输入；不记录消息、客户端、密钥或模型响应。
        keys = ("request", "attraction_pois", "attraction_preferences", "hotel_pois",
                "restaurant_pois", "breakfast_pois", "weather_info", "warnings")
        self.stay_counts = {k + "_count": len(state[k + "_pois"])
                            for k in ("hotel", "restaurant", "breakfast")}
        self.decision_input = jsonable_encoder({k: state[k] for k in keys if k in state})
        return super()._select(state)

    def _keyword_response(self, purpose, system_prompt, request, defaults):
        intent = super()._keyword_response(purpose, system_prompt, request, defaults)
        if self.variant == "A" and purpose == "visit_keywords":
            return {k: v for k, v in intent.items() if k != "偏好词"}
        return intent

    def _diverse_attractions(self, groups, limit):
        self.raw_groups = groups
        self.limit = limit
        return super()._diverse_attractions(groups, limit)

    def _visits(self, state):
        if self.variant == "B":
            result = self.snapshot.copy()
            if result["attraction_preferences"]:
                unique = {}
                for group in self.raw_groups:
                    for poi in group:
                        unique.setdefault(poi["id"], poi)
                result["attraction_pois"] = self.enrich(list(unique.values())[:self.limit])
            if result["visit_notes"]:
                obs.mark_degraded(snapshot_incomplete=True)
        else:
            result = super()._visits(state)
            if self.variant == "C":
                self.snapshot = result
        self.candidates = [{k: p.get(k) for k in ("id", "name", "type", "address")}
                           for p in result["attraction_pois"]]
        self.expansions = result["attraction_preferences"]
        return result


@contextmanager
def tracing(live, release):
    provider = TracerProvider()
    memory = InMemorySpanExporter()
    options = dict(tracer_provider=provider, release=release)
    if live:
        settings = get_settings()
        if not all((settings.langfuse_base_url, settings.langfuse_public_key,
                    settings.langfuse_secret_key.get_secret_value())):
            raise ValueError("缺少 Langfuse 配置")
        provider.add_span_processor(SimpleSpanProcessor(memory))
        client = Langfuse(**options, environment="myagent-benchmark",
                          public_key=settings.langfuse_public_key,
                          secret_key=settings.langfuse_secret_key.get_secret_value(),
                          base_url=settings.langfuse_base_url,
                          should_export_span=lambda span: span.name.startswith("myagent."))
    else:
        client = Langfuse(**options, environment="myagent-offline", span_exporter=memory,
                          public_key=uuid4().hex, secret_key="offline", base_url="https://offline.invalid")
    try:
        if live and not client.auth_check():
            raise RuntimeError("Langfuse 认证失败")
        with patch.object(obs, "get_trace_client", return_value=client):
            yield client, memory
    finally:
        client.shutdown()


def measure(spans, tags):
    roots = [s for s in spans if s.parent is None]
    if len(roots) != 1 or roots[0].name != "myagent.trip.verified":
        raise ValueError("缺少独立的规划根节点")
    root = roots[0]
    ids = {s.context.span_id for s in spans}
    tools = Counter()
    usage = []
    steps = []
    for span in spans:
        if span.context.trace_id != root.context.trace_id or (span.parent and span.parent.span_id not in ids):
            raise ValueError("trace 父子关系异常")
        attrs = span.attributes
        meta = {k.removeprefix("langfuse.observation.metadata."): json.loads(v)
                for k, v in attrs.items() if k.startswith("langfuse.observation.metadata.")}
        if any(meta.get(k) != v for k, v in tags.items()):
            raise ValueError("实验分组不一致")
        if span.name.startswith("myagent.mcp.maps_"):
            tools[span.name.split(".")[-1]] += 1
        item = dict(name=span.name, status=meta.get("status"),
                    start_ms=round((span.start_time-root.start_time)/1e6, 3),
                    ms=round((span.end_time-span.start_time)/1e6, 3))
        if span.name.startswith("myagent.llm."):
            item["usage"] = json.loads(attrs.get("langfuse.observation.usage_details", "{}"))
            usage.append(item["usage"])
        if span is root:
            fields = meta
        steps.append(item)
    known = bool(usage) and all("input" in u and "output" in u for u in usage)
    if any("langfuse.observation.input" in s.attributes or
           "langfuse.observation.output" in s.attributes for s in spans):
        raise ValueError("观测中包含原始输入输出")
    return dict(trace_id=format(root.context.trace_id, "032x"), status=fields["status"],
                first_stage_ms=fields.get("first_stage_ms"), model_calls=len(usage),
                mcp_calls=sum(tools.values()), tools=tools, steps=steps,
                input_tokens=sum(u["input"]+u.get("input_cached_tokens",0) for u in usage) if known else None,
                output_tokens=sum(u["output"]+u.get("output_reasoning_tokens",0) for u in usage) if known else None,
                reasoning_tokens=sum(u.get("output_reasoning_tokens",0) for u in usage) if known else None)


def execute(api, planner, tracer, tags, req):
    client, memory = tracer
    memory.clear()
    planner.decision_input = None
    baseline = tags["variant"] == "baseline"
    gate = planner.reference_gate if baseline else shared_gate
    run = QueryRun(batch=planner.batch, governed=not baseline,
                   gate=gate if tags["mode"] == "live" else None)
    planner.variant = tags["variant"]
    planner.candidates = []
    planner.stay_counts = {}
    planner.expansions = []
    planner.graph = {"serial": planner.serial, "baseline": planner.combined,
                     "managed": planner.combined}.get(planner.variant, planner.parallel)
    row = dict(**tags, complete=False, selected=[], status="error", candidates=[],
               replay=planner.variant == "B")
    class GroupedObservation(obs.Observation):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.fields.update(tags)

    with patch.object(obs, "Observation", GroupedObservation), patch.object(verified_trip, "QueryRun", return_value=run):
        started = perf_counter()
        response = api.post("/api/trip/verified", json=req.model_dump())
        row["elapsed_ms"] = round((perf_counter()-started)*1000, 3)
    client.flush()
    row.update(measure(memory.get_finished_spans(), tags))
    row.update(candidates=planner.candidates, expansion_count=len(planner.expansions))
    if planner.variant in {"B", "C"}:
        snapshot = json.dumps([planner.expansions, planner.raw_groups], sort_keys=True, default=str)
        row["snapshot_sha256"] = sha256(snapshot.encode()).hexdigest()
        if planner.variant == "C":
            row["source_ids"] = [[p["id"] for p in group] for group in planner.raw_groups]
    events = [json.loads(line) for line in response.text.splitlines()]
    if row["status"] not in {"ok", "degraded"} or not response.is_success or not events or "plan" not in events[-1] or any("error" in e for e in events):
        row.update(status="error", failure="response")
    else:
        row.update(inspect_plan(events[-1]["plan"], req, planner.candidates))
    row["diagnostics"] = run.events
    row["amap_calls"] = run.budget.used
    row.update(planner.stay_counts, attraction_count=len(planner.candidates),
               selected_count=len(row["selected"]),
               text_calls=row["tools"].get("maps_text_search", 0),
               around_calls=row["tools"].get("maps_around_search", 0),
               detail_calls=row["tools"].get("maps_search_detail", 0),
               weather_calls=row["tools"].get("maps_weather", 0))
    return row


def run(args):
    dataset = "preference" if args.experiment == "preference" else "performance"
    file = BASE/"benchmarks"/"datasets"/(dataset+"_cases.json")
    cases = json.loads(file.read_text(encoding="utf8"))
    if args.experiment in ("smoke", "governance"):
        index = {case["id"]: case for case in cases}
        ids = STAGE5 if args.experiment == "governance" else (STAGE5[0], STAGE5[4])
        cases = [index[key] for key in ids]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
        if {c["id"] for c in cases} != set(args.case):
            raise ValueError("用例编号与实验集不匹配")
    release = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BASE, text=True).strip()
    run_id = datetime.now(SHANGHAI).strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8]
    mode = "live" if args.live else "offline"
    folder = BASE/"benchmark_results"/f"{mode}-{args.experiment}-{run_id}"
    folder.mkdir(parents=True)
    print(folder, flush=True)
    day = args.date or datetime.now(SHANGHAI).date()
    plan = list(schedule(args.experiment, cases, args.rounds))
    expected = sum(len(order) for _, _, order in plan)
    warmup = args.experiment == "performance"
    app = FastAPI()
    app.include_router(verified_trip.router, prefix="/api/trip")
    if args.live:
        planner = BenchPlanner()
    else:
        with patch.object(get_settings(), "amap_api_key", "offline"):
            planner = BenchPlanner(llm=OfflineModel())
        planner.amap = OfflineMap()
        planner.query_tools._client = planner.amap.session
    planner.batch = Budget(args.budget)
    planner.reference_gate = Gate(get_settings().amap_qps, 2)
    planner.combined = planner._build_graph(split=False)
    planner.parallel = planner.graph
    planner.serial = planner._build_graph(serial=True)
    write_json(folder/"manifest.json", dict(mode=mode, release=release, cases=cases,
               experiment=args.experiment, date=str(day), rounds=args.rounds, run_id=run_id,
               model=planner.llm.model_name, expected_runs=expected,
               budget=args.budget, qps=get_settings().amap_qps,
               detail_concurrency=get_settings().amap_detail_concurrency,
               warmup_case=cases[0]["id"] if warmup else None,
               schedule=[dict(round=r, case_id=c["id"], order=o) for r,c,o in plan]))
    failures = 0
    with tracing(args.live, release) as tracer, TestClient(app) as api, \
            patch.object(verified_trip, "get_trip_planner_agent", return_value=planner), \
            (folder/"runs.jsonl").open("x", encoding="utf8") as log:
        if warmup:
            plan.insert(0, (0, cases[0], ["parallel"]))
        for repeat, case, order in plan:
            req = request_for(case, day)
            planner.snapshot = None
            planner.raw_groups = []
            if not args.live:
                planner.llm.days = req.travel_days
                planner.amap.dates = [str(date.fromisoformat(req.start_date)+timedelta(days=i))
                                      for i in range(req.travel_days)]
            for position, variant in enumerate(order, 1):
                if planner.batch.stop or planner.batch.used >= planner.batch.limit:
                    print("stopped", planner.batch.stop or "budget", planner.batch.used)
                    return 1
                tags = dict(experiment=args.experiment if repeat else "performance_warmup", case_id=case["id"], variant=variant,
                            round=repeat, travel_days=req.travel_days, run_id=run_id, mode=mode)
                try:
                    row = execute(api, planner, tracer, tags, req)
                    if planner.decision_input is not None:
                        path = folder / (row["trace_id"] + ".decision.json")
                        write_json(path, planner.decision_input)
                        row["decision_sha256"] = sha256(path.read_bytes()).hexdigest()
                except Exception as exc:
                    row = dict(**tags, complete=False, status="error", failure=type(exc).__name__,
                               candidates=[], selected=[])
                row["position"] = position
                row["batch_used"] = planner.batch.used
                print(case["id"], variant, row["status"], "amap", planner.batch.used, flush=True)
                if not repeat:
                    write_json(folder/"warmup.json", row)
                    if not row["complete"] or row["status"] != "ok":
                        raise RuntimeError("预热未通过，已停止，见 warmup.json")
                    continue
                if not row["complete"] or row["status"] == "error":
                    failures += 1
                    print(case["id"], variant, row.get("failure", "incomplete"), flush=True)
                log.write(json.dumps(row, ensure_ascii=False)+"\n")
                log.flush()
                if args.live and (planner.batch.stop or row["status"] == "error"):
                    print("stopped", planner.batch.stop or "error", flush=True)
                    return 1
    print("runs", expected, "failures/incomplete", failures)
    evaluate(folder)
    return int(bool(failures))


def local_connect(sock, address):
    # Windows 的事件循环通过本机回环 socket 唤醒。
    if address[0] not in ("127.0.0.1", "::1"):
        raise AssertionError("离线模式禁止联网")
    return original_connect(sock, address)


original_connect = socket.socket.connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=["performance", "preference", "smoke", "governance", "score"])
    parser.add_argument("--case", action="append")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--live", action="store_true", help="使用真实模型、高德及 Langfuse Cloud")
    parser.add_argument("--budget", type=int, default=None)
    parser.add_argument("--folder", type=Path)
    args = parser.parse_args()
    if args.experiment == "score":
        if not args.folder or args.live:
            parser.error("score 仅接受本地 --folder")
        print(json.dumps(evaluate(args.folder), ensure_ascii=False, indent=2))
        return 0
    if args.budget is None:
        args.budget = 650 if args.live else 10000
    if args.budget < 1:
        parser.error("--budget 必须为正数")
    if args.rounds < 1 or args.folder:
        parser.error("轮次必须为正数，--folder 仅用于 score")
    if not args.live:
        os.environ["NO_PROXY"] = "*"
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        # 禁止意外访问模型、高德、Cloud 或其它网络服务。
        with patch("socket.socket.connect", local_connect), \
                patch("app.services.graph_amap_mcp.amap_command", side_effect=AssertionError("禁止启动高德")):
            return run(args)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
