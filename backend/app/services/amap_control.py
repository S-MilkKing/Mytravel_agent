"""一次规划内共享的本地诊断。仅实验脚本持久化，不进入 Langfuse。"""
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from time import monotonic

current = ContextVar("amap_run", default=None)
category = ContextVar("amap_category", default="other")


class QueryRun:
    def __init__(self):
        self.lock = Lock()
        self.events = []
        self.started = monotonic()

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
def section(name):
    with bind(category, name):
        started = monotonic()
        try:
            yield
        finally:
            if run := current.get():
                run.log("section", elapsed_ms=round((monotonic()-started)*1000, 2))
