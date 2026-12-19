"""仅为完整规划导出显式构造的 Langfuse 观测。"""

import logging
from asyncio import CancelledError
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache, wraps
from threading import Event
from time import perf_counter

from ..config import get_settings
from .amap_control import section

log = logging.getLogger(__name__)
_current_observation = ContextVar("trip_current_observation", default=None)
_prefix = "myagent."


@lru_cache(maxsize=1)
def get_trace_client():
    settings = get_settings()
    if not settings.langfuse_enabled:
        return None
    if not all((settings.langfuse_public_key, settings.langfuse_secret_key.get_secret_value(),
                settings.langfuse_base_url)):
        log.warning("Langfuse 已启用但项目配置不完整，本进程继续提供行程规划。")
        return None
    try:
        from langfuse import Langfuse
        from opentelemetry.sdk.trace import TracerProvider

        return Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key.get_secret_value(),
            base_url=settings.langfuse_base_url,
            environment=settings.langfuse_environment,
            release=settings.langfuse_release,
            timeout=5,
            tracer_provider=TracerProvider(),
            should_export_span=lambda span: span.name.startswith(_prefix),
        )
    except Exception:
        log.warning("Langfuse 初始化失败，本进程继续提供行程规划。")
        return None


def shutdown_tracing():
    if get_trace_client.cache_info().currsize == 0:
        return
    client = get_trace_client()
    if client is not None:
        try:
            client.shutdown()
        except Exception:
            log.warning("Langfuse 关闭失败。")
    get_trace_client.cache_clear()


class Observation:
    def __init__(self, client, name, kind, parent, version=None):
        self.client = client
        self.started = perf_counter()
        self.fields = {}
        self.degraded = parent.degraded if parent is not None else Event()
        self.span = None
        try:
            if parent is None:
                from opentelemetry.context import Context, attach, detach

                token = attach(Context())
                try:
                    self.span = client.start_observation(name=_prefix + name, as_type=kind, version=version)
                finally:
                    detach(token)
            elif parent.span is not None:
                self.span = parent.span.start_observation(name=_prefix + name, as_type=kind)
        except Exception:
            log.debug("Langfuse 无法开始观测。")

    def elapsed(self):
        return round((perf_counter() - self.started) * 1000, 2)

    def finish(self, **generation):
        if self.span is None:
            return
        try:
            status = self.fields.setdefault("status", "ok")
            level = {
                "error": "ERROR", "timeout": "ERROR", "blocked": "WARNING",
                "degraded": "WARNING", "closed": "WARNING", "cancelled": "WARNING",
            }.get(status, "DEFAULT")
            self.span.update(metadata=self.fields, level=level, **generation)
        except Exception:
            log.debug("Langfuse 无法更新观测。")
        finally:
            try:
                self.span.end()
            except Exception:
                log.debug("Langfuse 无法结束观测。")

    @contextmanager
    def activate(self):
        token = _current_observation.set(self)
        try:
            yield
        finally:
            _current_observation.reset(token)


def observe_trip(has_soft_preference):
    client = get_trace_client()
    if client is None:
        return None
    settings = get_settings()
    root = Observation(client, "trip.verified", "span", None,
                       version=settings.langfuse_release or settings.app_version)
    root.fields.update(has_soft_preference=has_soft_preference, status="closed")
    return root


def record(**fields):
    current = _current_observation.get()
    if current is not None:
        current.fields.update(fields)


def mark_degraded(**fields):
    current = _current_observation.get()
    if current is not None:
        current.degraded.set()
        current.fields.update(status="degraded", **fields)


@contextmanager
def observe(name, kind="span"):
    parent = _current_observation.get()
    if parent is None:
        yield None
        return
    step = Observation(parent.client, name, kind, parent)
    generation = {}
    with step.activate():
        try:
            yield generation
        except CancelledError:
            step.fields.setdefault("status", "cancelled")
            raise
        except TimeoutError:
            step.fields.setdefault("status", "timeout")
            raise
        except Exception:
            step.fields.setdefault("status", "error")
            raise
        finally:
            step.finish(**generation)


def observed_node(name, run, kind="chain"):
    @wraps(run)
    def invoke(state):
        with section(name), observe("graph." + name, kind):
            result = run(state)
            if _current_observation.get() is None:
                return result
            candidate_counts = {
                key + "_count": len(result[key]) for key in (
                    "attraction_pois", "attraction_preferences", "hotel_pois",
                    "restaurant_pois", "breakfast_pois", "weather_info",
                    "visit_notes", "stay_notes", "weather_notes", "warnings",
                ) if key in result
            }
            record(**candidate_counts)
            return result
    return invoke


def invoke_model(llm, purpose, messages):
    with observe("llm." + purpose, "generation") as generation:
        if generation is None:
            return llm.invoke(messages)
        model_name = getattr(llm, "model_name", None)
        if isinstance(model_name, str):
            generation["model"] = model_name
        response = llm.invoke(messages)
        usage = getattr(response, "usage_metadata", None)
        if isinstance(usage, Mapping):
            details = {}
            for direction, subtype, target in (
                ("input", "cache_read", "input_cached_tokens"),
                ("output", "reasoning", "output_reasoning_tokens"),
            ):
                tokens = usage.get(direction + "_tokens")
                if type(tokens) is not int or tokens < 0:
                    continue
                breakdown = usage.get(direction + "_token_details")
                subset = breakdown.get(subtype) if isinstance(breakdown, Mapping) else None
                if type(subset) is int and 0 < subset <= tokens:
                    details[target] = subset
                    tokens -= subset
                details[direction] = tokens
            total = usage.get("total_tokens")
            if type(total) is int and total >= 0:
                details["total"] = total
            if details:
                generation["usage_details"] = details
        record(usage_available="usage_details" in generation)
        return response
