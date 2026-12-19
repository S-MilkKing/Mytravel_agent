"""可信行程的分阶段响应和单日调整预览。"""
import json
import logging
from datetime import date

import anyio
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ...agents.langgraph_trip_planner import get_trip_planner_agent
from ...models.schemas import DayPlan, TripRequest
from ...services.amap_control import QueryRun, bind, current
from ...services.day_routes import walk_day
from ...services.trip_observability import observe, observe_trip, record
from ...services.poi_candidates import (
    attraction_from_poi, hotel_from_poi, nearby_hotel_candidates, poi_location, valid_pois,
)

# httpx 的 INFO 请求日志会带上高德 URL 查询参数。
logging.getLogger("httpx").setLevel(logging.WARNING)
router = APIRouter()
STAGES = {"visits": "游览子 Agent 已返回", "stay": "食宿子 Agent 已返回",
          "hotel": "住宿子 Agent 已返回", "dining": "餐饮子 Agent 已返回",
          "weather": "天气子 Agent 已返回", "planner": "规划子 Agent 已汇总", "hotel_backfill": "已检查需住宿日期的附近酒店", "assemble": "已整理行程"}


def event(**data):
    return json.dumps(data, ensure_ascii=False) + "\n"


@router.post("/verified")
def verified(request: TripRequest):
    try:
        if (date.fromisoformat(request.end_date) - date.fromisoformat(request.start_date)).days + 1 != request.travel_days:
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "日期和旅行天数不一致")

    if request.budget_limits:
        try:
            request.budget_limits.to_budget()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    def generate(trip):
        degraded = False
        try:
            planner = get_trip_planner_agent()
            for update in planner.graph.stream({"request": request, "warnings": []}, stream_mode="updates"):
                for node, state in update.items():
                    if trip is not None and "first_stage_ms" not in trip.fields:
                        trip.fields["first_stage_ms"] = trip.elapsed()
                    yield event(stage=STAGES[node])
                    if node == "assemble":
                        plan = state["plan"]
                        if request.transportation == "步行":
                            for day in plan.days:
                                with observe("web.walk_day"):
                                    walk_day(day, planner.amap)
                                    missing = sum(leg.meters is None for leg in day.walking_legs)
                                    record(day_index=day.day_index, unavailable_legs=missing,
                                           status="degraded" if missing else "ok")
                                degraded = degraded or bool(missing)
                                yield event(stage=f"已检查第{day.day_index + 1}天步行路段")
                        payload = event(plan=plan.model_dump())
                        if trip is not None:
                            record(status="degraded" if degraded or trip.degraded.is_set() else "ok",
                                   terminal_ms=trip.elapsed())
                        yield payload
        except Exception:
            if trip is not None:
                record(status="error", terminal_ms=trip.elapsed())
            yield event(error="本次未能取得完整行程，请检查服务配置或重试。")
    def traced_events():
        trip = observe_trip(bool((request.free_text_input or "").strip()))
        events = generate(trip)
        if trip is None:
            yield from events
            return
        try:
            while True:
                # Starlette 可以在不同线程中推进相邻的 NDJSON 行。
                with trip.activate():
                    try:
                        chunk = next(events)
                    except StopIteration:
                        return
                yield chunk
        finally:
            with trip.activate():
                try:
                    events.close()
                finally:
                    trip.finish()

    async def response_body():
        events = traced_events()
        try:
            with bind(current, QueryRun()):
                async for chunk in iterate_in_threadpool(events):
                    yield chunk
        finally:
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(events.close)

    return StreamingResponse(response_body(), media_type="application/x-ndjson")


class HotelQuery(BaseModel):
    city: str = Field(min_length=1, max_length=100)
    preference: str = Field(min_length=1, max_length=100)
    day: DayPlan | None = None


@router.post("/hotel-retry")
def retry_hotel(query: HotelQuery):
    first = query.day.attractions[0].location if query.day and query.day.attractions else None
    try:
        planner = get_trip_planner_agent()
        if first:
            candidates = planner.nearby_hotels(first, query.preference, generic_fallback=True)
        else:
            pois = planner.query_tools.search_pois(query.city, query.preference, 8)
            ranked = nearby_hotel_candidates(valid_pois(pois), None)
            candidates = [hotel_from_poi(poi) for poi in planner.enrich(ranked)]
    except Exception:
        raise HTTPException(503, "酒店查询暂不可用")
    if candidates:
        return {**candidates[0].model_dump(), "hotel_options": candidates[1:4]}
    raise HTTPException(404, "未查到符合条件的酒店")


class DayChange(BaseModel):
    city: str = Field(min_length=1, max_length=100)
    day: DayPlan
    locked: list[int] = Field(default_factory=list)
    keywords: str = Field(default="", max_length=120)
    exclude_ids: list[str] = Field(default_factory=list, max_length=300)
    optimize: bool = False


@router.post("/day-preview", response_model=DayPlan)
def preview(change: DayChange):
    day = change.day
    if not 1 <= len(day.attractions) <= 3 or any(i not in range(len(day.attractions)) for i in change.locked):
        raise HTTPException(422, "仅支持调整含一至三个景点的日期")
    planner = get_trip_planner_agent()
    if change.keywords.strip():
        slots = [i for i in range(len(day.attractions)) if i not in change.locked]
        if not slots:
            raise HTTPException(422, "请至少解锁一个需要替换的景点")
        try:
            pois = planner.enrich(planner.query_tools.search_pois(change.city, change.keywords.strip()))
        except Exception:
            raise HTTPException(503, "候选查询暂不可用，请重试")
        used = set(change.exclude_ids) | {a.poi_id for a in day.attractions}
        for index in slots:
            for poi in pois:
                location = poi_location(poi)
                if poi.get("id") and poi["id"] not in used and poi.get("name") and location:
                    day.attractions[index] = attraction_from_poi(poi)
                    used.add(poi["id"])
                    break
            else:
                raise HTTPException(422, "符合要求的同城新景点不足，请更换关键词")
        day.description = "游览：" + "、".join(a.name for a in day.attractions)
    if day.transportation == "步行" or change.optimize:
        day.transportation = "步行"
        walk_day(day, planner.amap, change.optimize, change.locked)
    return day
