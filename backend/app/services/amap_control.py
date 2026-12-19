"""一次规划内共享的本地诊断。仅实验脚本持久化，不进入 Langfuse。"""
import asyncio
from concurrent.futures import Future
from contextlib import asynccontextmanager, contextmanager
from time import sleep

from ..config import get_settings
from contextvars import ContextVar
from threading import Lock
from time import monotonic

current = ContextVar("amap_run", default=None)
target = ContextVar("detail_target", default=None)
category = ContextVar("amap_category", default="other")


RATE = {"10014", "10019", "10020", "10021", "QPS_HAS_EXCEEDED_THE_LIMIT",
        "CQPS_HAS_EXCEEDED_THE_LIMIT", "CKQPS_HAS_EXCEEDED_THE_LIMIT", "CUQPS_HAS_EXCEEDED_THE_LIMIT"}
DAILY = {"10003", "10022", "DAILY_QUERY_OVER_LIMIT", "USER_DAILY_QUERY_OVER_LIMIT"}


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    def __init__(self, limit):
        self.limit = limit
        self.used = 0
        self.stop = None
        self.lock = Lock()

    def take(self):
        with self.lock:
            if self.stop or self.used >= self.limit:
                self.stop = self.stop or "budget"
                raise BudgetExceeded(self.stop)
            self.used += 1

    def halt(self, reason):
        with self.lock:
            self.stop = reason


class Gate:
    """各线程/事件循环共用。仅在锁内更新许可状态，锁外等待。"""
    def __init__(self, qps, details=1):
        self.lock = Lock()
        self.interval = 1 / qps
        self.next_start = 0
        self.details = details
        self.active = 0

    def delay(self, detail):
        with self.lock:
            now = monotonic()
            if now < self.next_start:
                return self.next_start - now
            if detail and self.active >= self.details:
                return 0.025
            self.next_start = now + self.interval
            self.active += int(detail)
            return 0

    def release(self, detail):
        with self.lock:
            self.active -= int(detail)


settings = get_settings()
shared_gate = Gate(settings.amap_qps, settings.amap_detail_concurrency)


class QueryRun:
    def __init__(self, *, gate=shared_gate, batch=None, limit=None, governed=True):
        self.gate = gate
        self.batch = batch
        self.budget = Budget(limit or settings.amap_request_budget)
        self.governed = governed
        self.lock = Lock()
        self.events = []
        self.details = {}
        self.started = monotonic()

    async def detail(self, identifier, fetch):
        if not self.governed:
            return await fetch()
        with self.lock:
            pending = self.details.get(identifier)
            if pending is None:
                pending = self.details[identifier] = Future()
                owner = True
            else:
                owner = False
        if not owner:
            self.log("cache_hit", merged=not pending.done())
            # 多个 asyncio.Runner 不能共享 asyncio.Future。取消等待者不影响发起者。
            return await asyncio.shield(asyncio.wrap_future(pending))
        try:
            result = await fetch()
        except BaseException as exc:
            with self.lock:
                self.details.pop(identifier, None)
            pending.set_exception(exc if isinstance(exc, Exception) else RuntimeError("详情请求已取消"))
            raise
        from .poi_candidates import valid_pois
        if result.get("id") != identifier or not valid_pois([result]):
            with self.lock:
                self.details.pop(identifier, None)
        pending.set_result(result)
        return result

    def charge(self):
        with self.lock:
            if self.budget.stop or self.budget.used >= self.budget.limit:
                raise BudgetExceeded(self.budget.stop or "budget")
            if self.batch:
                self.batch.take()
            self.budget.used += 1

    def block(self, code):
        if code in RATE:
            return
        reason = "daily" if code in DAILY else "access"
        with self.lock:
            self.budget.halt(reason)
            if self.batch:
                self.batch.halt(reason)

    @asynccontextmanager
    async def permit(self, name):
        start = monotonic()
        detail = name == "maps_search_detail"
        if self.gate:
            while delay := self.gate.delay(detail):
                await asyncio.sleep(delay)
        try:
            self.charge()
            yield round((monotonic()-start)*1000, 2)
        finally:
            if self.gate:
                self.gate.release(detail)

    @contextmanager
    def web(self, detail):
        start = monotonic()
        if self.gate:
            while delay := self.gate.delay(detail):
                if monotonic()-start > 30:
                    raise BudgetExceeded("wait_timeout")
                sleep(delay)
        try:
            self.charge()
            sent = monotonic()
            try:
                yield
            finally:
                self.log("web_detail" if detail else "web_other",
                         wait_ms=round((sent-start)*1000, 2),
                         upstream_ms=round((monotonic()-sent)*1000, 2))
        finally:
            if self.gate:
                self.gate.release(detail)

    def log(self, tool, **metrics):
        with self.lock:
            self.events.append(dict(tool=tool, category=category.get(),
                                    at_ms=round((monotonic()-self.started)*1000, 2), **metrics))


@contextmanager
def bind(var, value):
    token = var.set(value)
    try:
        yield
    finally:
        var.reset(token)


@contextmanager
def section(name, needed=None):
    with bind(category, name), bind(target, needed):
        started = monotonic()
        try:
            yield
        finally:
            if run := current.get():
                run.log("section", elapsed_ms=round((monotonic()-started)*1000, 2))
