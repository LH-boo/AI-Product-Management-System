"""进程内累计统计，不记录用户输入、令牌或模型路径。"""
from functools import wraps
from threading import Lock
from time import perf_counter, time

_lock = Lock()
_stats = {}


def measured(key):
    def decorate(fn):
        @wraps(fn)
        def run(*args, **kwargs):
            start = perf_counter()
            success = False
            try:
                result = fn(*args, **kwargs)
                success = True
                return result
            finally:
                elapsed = round((perf_counter() - start) * 1000, 1)
                with _lock:
                    row = _stats.setdefault(key, {"calls": 0, "errors": 0})
                    row["calls"] += 1
                    row["errors"] += int(not success)
                    row.update(ms=elapsed, success=success, timestamp=int(time()))
        return run
    return decorate


def snapshot(key):
    with _lock:
        return dict(_stats.get(key, {"calls": 0, "errors": 0}))
