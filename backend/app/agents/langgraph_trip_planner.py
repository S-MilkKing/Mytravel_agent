"""LangChain tools and a LangGraph workflow for the existing trip API."""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from functools import lru_cache
from typing import Any, TypedDict

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph

from ..config import get_settings
from ..models.schemas import DayPlan, Meal, TripPlan, TripRequest, WeatherInfo
from ..services.amap_control import QueryRun, bind, current, section
from ..services.amap_toolkit import AmapToolkit
from ..services.amap_web import AmapClient
from ..services.graph_amap_mcp import AmapAccessBlocked, GraphAmapMCP
from ..services.trip_observability import invoke_model, mark_degraded, observed_node, record
from ..services.poi_candidates import (
    attraction_from_poi,
    hotel_from_poi,
    nearby_hotel_candidates,
    normalized_text,
    poi_address,
    poi_business,
    poi_location,
    positive_number,
    rank_meals,
    valid_pois,
)

from .langgraph_prompts import (
    ATTRACTION_AGENT_PROMPT,
    PLANNER_AGENT_PROMPT,
    PLANNER_INPUT_TEMPLATE,
    STAY_AGENT_PROMPT,
    HOTEL_AGENT_PROMPT,
    DINING_AGENT_PROMPT,
    TRIP_ADVICE_INPUT_TEMPLATE,
    TRIP_ADVICE_PROMPT,
    WEATHER_AGENT_PROMPT,
)

log = logging.getLogger(__name__)


class TripState(TypedDict, total=False):
    request: TripRequest
    attraction_pois: list[dict]
    attraction_preferences: list[str]
    preference_note: str
    hotel_pois: list[dict]
    restaurant_pois: list[dict]
    breakfast_pois: list[dict]
    visit_notes: list[str]
    stay_notes: list[str]
    hotel_notes: list[str]
    dining_notes: list[str]
    hotel_lookup_blocked: bool
    weather_notes: list[str]
    lodging_choices: list[int]
    meal_choices: list[int]
    selection: list[list[int]]
    weather_info: list[WeatherInfo]
    days: list[DayPlan]
    suggestions: str
    warnings: list[str]
    plan: TripPlan


class LangGraphTripPlanner:
    """Preserve plan_trip(TripRequest) -> TripPlan for the current FastAPI route."""

    name = "LangGraphTripPlanner"

    def __init__(self, amap: AmapClient | None = None, llm: Any | None = None):
        settings = get_settings()
        self.amap = amap or AmapClient(settings.amap_api_key)
        self.query_tools = amap or GraphAmapMCP(self.amap.key)
        self.toolkit = AmapToolkit(self.query_tools)

        if llm is None:
            api_key = settings.llm_api_key
            if not api_key:
                raise ValueError("请在 backend/.env 中配置 LLM_API_KEY")
            llm = ChatOpenAI(
                model=settings.llm_model_id or "gpt-4o-mini",
                api_key=api_key,
                base_url=settings.llm_base_url or None,
                timeout=60,
            )
        self.llm = llm
        self.graph = self._build_graph()

    def _build_graph(self, *, serial=False, split=True):
        builder = StateGraph(TripState)
        food_and_stay = {"hotel": self._hotel, "dining": self._dining} if split else {"stay": self._stay}
        branches = {"visits": self._visits, **food_and_stay, "weather": self._weather_agent}
        previous = START
        for role, agent in branches.items():
            builder.add_node(role, observed_node(role, agent, "agent"))
            builder.add_edge(previous if serial else START, role)
            previous = role
        builder.add_node("planner", observed_node("planner", self._planner, "agent"))
        builder.add_node("hotel_backfill", observed_node("hotel_backfill", self._hotel_backfill))
        builder.add_node("assemble", observed_node("assemble", self._assemble))
        builder.add_edge(previous if serial else list(branches), "planner")
        builder.add_conditional_edges("planner", self._route_after_planning,
                                      {"hotel_backfill": "hotel_backfill", "assemble": "assemble"})
        builder.add_edge("hotel_backfill", "assemble")
        builder.add_edge("assemble", END)
        return builder.compile()

    def plan_trip(self, request: TripRequest) -> TripPlan:
        start = date.fromisoformat(request.start_date)
        end = date.fromisoformat(request.end_date)
        if (end - start).days + 1 != request.travel_days:
            raise ValueError("开始日期、结束日期与旅行天数不一致")
        with bind(current, QueryRun()):
            result = self.graph.invoke({"request": request, "warnings": []})
        return result["plan"]

    def _keyword_response(self, purpose, system_prompt, request, defaults):
        try:
            answer = invoke_model(self.llm, purpose, [
                SystemMessage(content=system_prompt),
                HumanMessage(content=json.dumps({"需求": request.model_dump(), "类别": defaults}, ensure_ascii=False)),
            ])
            data = json.loads(answer.content.strip().removeprefix("```json").removesuffix("```").strip())
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        mark_degraded(fallback="default_keywords")
        return {}

    @staticmethod
    def _search_term(value):
        term = normalized_text(value)
        return term if len(term) <= 30 else ""

    def _keywords(self, purpose, system_prompt, request, defaults):
        data = self._keyword_response(purpose, system_prompt, request, defaults)
        return {key: self._search_term(data.get(key)) or default for key, default in defaults.items()}

    def enrich(self, rows):
        fetch = getattr(self.amap, "poi_fields", None)
        details = fetch(list(dict.fromkeys(row["id"] for row in rows if row.get("id")))) if fetch else {}
        return [{**row, **{key: value for key, value in details.get(row.get("id"), {}).items()
                            if key in ("business", "photos")}} for row in rows]

    def _visits(self, state):
        req = state["request"]
        default = req.preferences[0] + "景点" if req.preferences else "景点"
        intent = self._keyword_response("visit_keywords", ATTRACTION_AGENT_PROMPT, req, {"景点": default})
        keyword = self._search_term(intent.get("景点")) or default
        expansions = intent.get("偏好词")
        preferences = []
        if normalized_text(req.free_text_input) and isinstance(expansions, list):
            terms = [self._search_term(value) for value in expansions]
            preferences = [term for term in dict.fromkeys(terms) if term and term != keyword][:2]

        limit = min(20, max(6, req.travel_days * 3))
        terms = [keyword, *preferences] if preferences else list(dict.fromkeys([keyword, "景点"]))
        # 给每个词分配详情查询额度，同时控制额外 MCP 调用。
        per_term_limit = min(limit, (limit + len(terms) - 1) // len(terms) + 1) if preferences else limit
        search = self.toolkit.tools_for("visits")["search_pois"]
        groups = []
        notes = []
        access_blocked = False
        for term in terms:
            try:
                rows = search.invoke({"city": req.city, "keywords": term, "limit": per_term_limit})
            except AmapAccessBlocked as exc:
                rows = exc.partial_pois
                access_blocked = True
                notes.append(f"{exc.reason}，已保留可核实的景点")
            except Exception as exc:
                log.warning("景点 MCP 查询失败（%s）", type(exc).__name__)
                if preferences:
                    notes.append("部分景点检索暂不可用")
                continue
            candidates = valid_pois(rows)
            groups.append(candidates)
            if access_blocked or (candidates and not preferences):
                break

        candidates = self._diverse_attractions(groups, limit) if preferences else next(
            (group for group in groups if group), [],
        )
        record(search_term_count=len(terms), access_blocked=access_blocked)
        if notes or not candidates:
            mark_degraded(visit_results_incomplete=True)
        if not candidates:
            notes.append("未查到可核实的同城景点")
        elif not access_blocked:
            candidates = self.enrich(candidates)
        return {"attraction_pois": candidates, "visit_notes": list(dict.fromkeys(notes)),
                "attraction_preferences": preferences}

    @staticmethod
    def _diverse_attractions(groups, limit):
        """轮流从每个检索词取候选，优先保留尚未覆盖的高德分类。"""
        groups = [
            [poi for poi in group if any(
                not category.startswith("商务住宅;")
                for category in normalized_text(poi.get("type")).split("|")
            )]
            for group in groups
        ]
        candidates = []
        used_ids = set()
        used_categories = set()
        while len(candidates) < limit:
            selected = False
            for group in groups:
                available = [poi for poi in group if poi["id"] not in used_ids]
                if not available:
                    continue
                poi = next(
                    (row for row in available
                     if (category := normalized_text(row.get("type"))) and category not in used_categories),
                    available[0],
                )
                candidates.append(poi)
                used_ids.add(poi["id"])
                used_categories.add(normalized_text(poi.get("type")))
                selected = True
                if len(candidates) == limit:
                    break
            if not selected:
                break
        return candidates

    def _stay(self, state):
        req = state["request"]
        terms = self._keywords(
            "stay_keywords", STAY_AGENT_PROMPT, req, {"酒店": req.accommodation, "餐厅": "餐厅", "早餐": "早餐店"},
        )
        return self._retrieve(state, "stay", terms)

    def _hotel(self, state):
        req = state["request"]
        terms = self._keywords("hotel_keywords", HOTEL_AGENT_PROMPT, req, {"酒店": req.accommodation})
        return self._retrieve(state, "hotel", terms)

    def _dining(self, state):
        terms = self._keywords("dining_keywords", DINING_AGENT_PROMPT, state["request"],
                               {"餐厅": "餐厅", "早餐": "早餐店"})
        return self._retrieve(state, "dining", terms)

    def _retrieve(self, state, role, terms):
        req = state["request"]
        search = self.toolkit.tools_for(role)["search_pois"]
        notes = []
        result = {role + "_notes": notes}
        if "酒店" in terms:
            result["hotel_lookup_blocked"] = False
        for category in terms:
            field = {"酒店": "hotel_pois", "餐厅": "restaurant_pois", "早餐": "breakfast_pois"}[category]
            try:
                nights = req.travel_days - 1 + int(req.include_final_night)
                needed = {"酒店": max(4, nights), "餐厅": max(4, 2 * req.travel_days),
                          "早餐": max(2, req.travel_days)}[category]
                with section(field, needed):
                    rows = search.invoke({
                        "city": req.city, "keywords": terms[category],
                        "limit": {"酒店": 10, "餐厅": 8, "早餐": 5}[category],
                    })
                    result[field] = self.enrich(valid_pois(rows))
                if not result[field]:
                    if category in ("餐厅", "早餐"):
                        mark_degraded(meal_candidates_incomplete=True)
                    notes.append(f"未找到匹配{category}")
            except Exception as exc:
                log.warning("%s MCP 查询失败（%s）", category, type(exc).__name__)
                mark_degraded(stay_query_incomplete=True)
                result[field] = []
                if isinstance(exc, AmapAccessBlocked):
                    result[field] = valid_pois(exc.partial_pois)
                if category == "酒店" and isinstance(exc, AmapAccessBlocked):
                    result["hotel_lookup_blocked"] = True
                    notes.append(f"{exc.reason}，已跳过酒店自动补查")
                elif isinstance(exc, AmapAccessBlocked):
                    notes.append(f"{exc.reason}，{category}候选可能不完整")
                else:
                    notes.append(f"{category}查询暂不可用")
        return result

    def _weather_agent(self, state):
        try:
            result = self._weather(state)
        except Exception:
            mark_degraded(forecast_incomplete=True)
            return {"weather_info": [], "weather_notes": ["天气查询暂不可用"]}
        notes = list(result["warnings"])
        if notes:
            mark_degraded(forecast_incomplete=True)
        if result["weather_info"]:
            try:
                answer = invoke_model(self.llm, "weather_summary", [
                    SystemMessage(content=WEATHER_AGENT_PROMPT),
                    HumanMessage(content=json.dumps([w.model_dump() for w in result["weather_info"]], ensure_ascii=False)),
                ])
                if isinstance(answer.content, str) and answer.content.strip():
                    notes.append(answer.content[:200])
            except Exception:
                mark_degraded(fallback="raw_forecast")
                notes.append("已保留原始天气预报")
        return {"weather_info": result["weather_info"], "weather_notes": notes}

    def _planner(self, state):
        combined = dict(state)
        combined["warnings"] = [note for key in ("visit_notes", "stay_notes", "hotel_notes",
                                                       "dining_notes", "weather_notes")
                                for note in state.get(key, [])]
        for step in (self._select, self._schedule, self._suggest):
            combined.update(step(combined))
        return {key: combined[key] for key in ("days", "suggestions", "warnings")}

    def _weather(self, state: TripState) -> dict:
        try:
            forecast = self.toolkit.tools_for("weather")["forecast"]
            casts = forecast.invoke({"city": state["request"].city})
        except (httpx.HTTPError, RuntimeError, ValueError) as exc:
            log.warning("Weather search failed: %s", type(exc).__name__)
            return {"weather_info": [], "warnings": state["warnings"] + ["天气查询暂不可用"]}
        dates = {
            (date.fromisoformat(state["request"].start_date) + timedelta(days=i)).isoformat()
            for i in range(state["request"].travel_days)
        }
        weather = [
            WeatherInfo(
                date=cast["date"],
                day_weather=cast.get("dayweather", ""),
                night_weather=cast.get("nightweather", ""),
                day_temp=cast.get("daytemp", 0),
                night_temp=cast.get("nighttemp", 0),
                wind_direction=cast.get("daywind", ""),
                wind_power=cast.get("daypower", ""),
            )
            for cast in casts
            if isinstance(cast, dict) and cast.get("date") in dates
        ]
        warnings = state["warnings"]
        if len(weather) < len(dates):
            warnings = warnings + ["部分出行日期尚无天气预报"]
        return {"weather_info": weather, "warnings": warnings}

    def _select(self, state: TripState) -> dict:
        """Let the model pick only known POI indices; validate before scheduling."""
        request = state["request"]
        if not state["attraction_pois"]:
            return {"selection": []}
        candidates = [
            {"index": i, "name": poi["name"], "location": poi["location"],
             "category": normalized_text(poi.get("type")),
             "business_area": normalized_text(poi_business(poi).get("business_area"))}
            for i, poi in enumerate(state["attraction_pois"])
        ]
        try:
            context = {field: [{"index": i, "name": p["name"], "location": p.get("location")}
                               for i, p in enumerate(state[field])] for field in ("hotel_pois", "restaurant_pois")}
            context["weather"] = [w.model_dump() for w in state["weather_info"]]
            context["notes"] = state["warnings"]
            preferences = state.get("attraction_preferences")
            if preferences:
                context["偏好检索词"] = preferences
            answer = invoke_model(self.llm, "select_candidates", [
                SystemMessage(content=PLANNER_AGENT_PROMPT),
                HumanMessage(content=PLANNER_INPUT_TEMPLATE.format(
                    city=request.city,
                    days=request.travel_days,
                    preferences=", ".join(request.preferences) or "无",
                    requirements=request.free_text_input or "无",
                    attractions=json.dumps(candidates, ensure_ascii=False),
                    context=json.dumps(context, ensure_ascii=False),
                )),
            ])
            content = answer.content if isinstance(answer.content, str) else str(answer.content)
            decision = json.loads(content[content.index("{"):content.rindex("}") + 1])
            selection = decision["days"]
            if not isinstance(selection, list) or len(selection) != request.travel_days:
                raise ValueError("模型返回的天数不正确")
            used: set[int] = set()
            for day in selection:
                if not isinstance(day, list) or len(day) > 3:
                    raise ValueError("模型返回的每日景点数不正确")
                for index in day:
                    if (type(index) is not int or index < 0
                            or index >= len(candidates) or index in used):
                        raise ValueError("模型返回无效或重复的景点编号")
                    used.add(index)
            if not used:
                raise ValueError("模型未选择景点")
            def choices(key, field):
                values = decision.get(key)
                if not isinstance(values, list) or len(values) != request.travel_days:
                    return []
                return [v if type(v) is int and 0 <= v < len(state[field]) else -1 for v in values]
            note = normalized_text(decision.get("preference_note")) if preferences else ""
            return {"selection": selection, "lodging_choices": choices("hotels", "hotel_pois"),
                    "meal_choices": choices("meals", "restaurant_pois"), "preference_note": note[:180]}
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            log.warning("LLM selection invalid: %s", exc)
        except Exception as exc:
            log.warning("LLM selection failed: %s", exc)
        mark_degraded(fallback="candidate_query_order")
        return {
            "selection": [],
            "warnings": state["warnings"] + ["模型景点安排不可用，已按查询顺序分配"],
        }

    def _schedule(self, state: TripState) -> dict:
        request = state["request"]
        attractions = [attraction_from_poi(poi) for poi in state["attraction_pois"]]
        hotels = [poi for poi in state["hotel_pois"] if poi.get("id") and poi.get("name") and poi_location(poi)]
        restaurants = [poi for poi in state["restaurant_pois"] if poi.get("name")]

        start = date.fromisoformat(request.start_date)
        days: list[DayPlan] = []
        for i in range(request.travel_days):
            if state["selection"]:
                day_attractions = [
                    attractions[index] for index in state["selection"][i]
                ]
            else:
                day_attractions = attractions[: request.travel_days * 3][i::request.travel_days]
            hotel_index = state["lodging_choices"][i] if state.get("lodging_choices") else 0
            first_stop = day_attractions[0].location if day_attractions else None
            preferred_hotel = hotels[hotel_index] if hotels and hotel_index >= 0 else None
            ranked_hotels = nearby_hotel_candidates(hotels, first_stop, preferred_hotel)
            hotel = hotel_from_poi(ranked_hotels[0], first_stop) if ranked_hotels else None
            hotel_options = [hotel_from_poi(poi, first_stop) for poi in ranked_hotels[1:]]

            meal_index = state["meal_choices"][i] if state.get("meal_choices") else i % max(1, len(restaurants))
            preferred_meal = restaurants[meal_index] if restaurants and meal_index >= 0 else None
            meal_stop = day_attractions[1].location if len(day_attractions) > 1 else first_stop
            meals = []
            meal_options = []
            last_stop = day_attractions[-1].location if day_attractions else None
            breakfast_stop = hotel.location if hotel else first_stop
            breakfast = state.get("breakfast_pois", [])
            used = set()
            for kind, candidates, stop, hour, preferred in (
                ("breakfast", breakfast, breakfast_stop, 8, None),
                ("lunch", restaurants, meal_stop, 12, preferred_meal),
                ("dinner", restaurants, last_stop, 19, None),
            ):
                ranked = rank_meals(candidates, stop, hour, preferred)
                distinct = [poi for poi in ranked if poi["id"] not in used]
                chosen = (distinct or ranked)[:4]
                if not chosen:
                    continue
                ordered = [Meal(
                    type=kind, name=str(poi["name"]), address=poi_address(poi), location=poi_location(poi),
                    reference_cost=positive_number(poi_business(poi).get("cost")),
                    opening_hours=normalized_text(poi_business(poi).get("opentime_week")) or None,
                ) for poi in chosen]
                used.add(chosen[0]["id"])
                meals.append(ordered[0])
                meal_options.extend(ordered[1:])
            names = "、".join(item.name for item in day_attractions)
            days.append(DayPlan(
                date=(start + timedelta(days=i)).isoformat(),
                day_index=i,
                description=f"游览：{names}" if names else "当天暂无可核实的景点安排",
                transportation=request.transportation,
                accommodation=request.accommodation,
                hotel=hotel,
                hotel_options=hotel_options,
                attractions=day_attractions,
                meals=meals,
                meal_options=meal_options,
            ))
        warnings = state["warnings"]
        if any(not day.attractions for day in days):
            warnings = warnings + ["可核实景点不足，部分日期未安排景点"]
        return {"days": days, "warnings": warnings}

    def _suggest(self, state: TripState) -> dict:
        request = state["request"]
        lines = [f"{day.date}: {', '.join(a.name for a in day.attractions) or '暂无景点'}" for day in state["days"]]
        weather = [f"{item.date}: {item.day_weather}" for item in state["weather_info"]]
        prompt = TRIP_ADVICE_INPUT_TEMPLATE.format(
            city=request.city,
            preferences=", ".join(request.preferences),
            requirements=request.free_text_input or "无",
            itinerary="；".join(lines),
            weather="；".join(weather) or "暂无",
        )
        try:
            answer = invoke_model(self.llm, "trip_advice", [
                SystemMessage(content=TRIP_ADVICE_PROMPT),
                HumanMessage(content=prompt),
            ])
            suggestions = answer.content if isinstance(answer.content, str) else str(answer.content)
            if not suggestions.strip():
                raise ValueError("模型返回空建议")
        except Exception as exc:
            log.warning("LLM suggestions failed: %s", exc)
            mark_degraded(advice_fallback=True)
            suggestions = "请出行前核实开放时间、门票、酒店价格和交通安排。"
            warnings = state["warnings"] + ["模型建议暂不可用"]
        else:
            warnings = state["warnings"]
        if note := state.get("preference_note"):
            suggestions += f"\n偏好取舍：{note}"
        return {"suggestions": suggestions, "warnings": warnings}

    def nearby_hotels(self, first_stop, preference, *, generic_fallback=False):
        search = self.toolkit.tools_for("hotel_backfill")["search_nearby"]
        arguments = {"location": first_stop.model_dump(), "keywords": preference}
        pois = search.invoke(arguments)
        if not pois and generic_fallback and preference != "酒店":
            pois = search.invoke({**arguments, "keywords": "酒店"})
        return self._hotels_from_candidates(pois, first_stop)

    def _hotels_from_candidates(self, pois, first_stop, *, enrich=True):
        ranked = nearby_hotel_candidates(valid_pois(pois), first_stop)
        return [hotel_from_poi(poi, first_stop) for poi in (self.enrich(ranked) if enrich else ranked)]

    def _days_needing_hotel(self, state):
        request = state["request"]
        nights = request.travel_days - 1 + int(request.include_final_night)
        if not request.accommodation.strip():
            return []
        return [day for day in state["days"][:nights] if day.attractions and not day.hotel and not day.hotel_options]

    def _route_after_planning(self, state):
        if not state.get("hotel_lookup_blocked") and self._days_needing_hotel(state):
            return "hotel_backfill"
        return "assemble"

    def _hotel_backfill(self, state):
        warnings = list(state["warnings"])
        days = list(state["days"])
        searched = {}
        days_needing_hotel = self._days_needing_hotel(state)
        record(trigger="no_nearby_hotel", requested_day_count=len(days_needing_hotel))
        for day in days_needing_hotel:
            stop = day.attractions[0].location
            center = (stop.longitude, stop.latitude)
            access_blocked = False
            if center not in searched:
                try:
                    searched[center] = self.nearby_hotels(stop, day.accommodation)
                except AmapAccessBlocked as exc:
                    warnings.append(f"{exc.reason}，已停止后续自动住宿补查")
                    searched[center] = self._hotels_from_candidates(exc.partial_pois, stop, enrich=False) if exc.partial_pois else None
                    access_blocked = True
                except Exception as exc:
                    log.warning("周边住宿补查失败（%s）", type(exc).__name__)
                    searched[center] = None
            hotels = searched[center]
            if access_blocked or not hotels:
                mark_degraded(hotel_backfill_incomplete=True)
            if hotels:
                days[day.day_index] = day.model_copy(update={"hotel": hotels[0], "hotel_options": hotels[1:]})
            elif hotels is None:
                warnings.append(f"{day.date} 周边住宿补查暂不可用")
            else:
                warnings.append(f"{day.date} 首站 5 公里内未查到符合条件的住宿")
            if access_blocked:
                break
        record(searched_first_stop_count=len(searched))
        return {"days": days, "warnings": warnings}

    def _assemble(self, state: TripState) -> dict:
        request = state["request"]
        notes = "；".join(state["warnings"])
        suggestions = state["suggestions"]
        if notes:
            suggestions += f"\n信息提示：{notes}。"

        return {"plan": TripPlan(
            city=request.city,
            start_date=request.start_date,
            end_date=request.end_date,
            days=state["days"],
            weather_info=state["weather_info"],
            overall_suggestions=suggestions,
            budget=request.budget_limits.to_budget() if request.budget_limits else None,
            include_final_night=request.include_final_night,
        )}


@lru_cache(maxsize=1)
def get_trip_planner_agent() -> LangGraphTripPlanner:
    return LangGraphTripPlanner()
