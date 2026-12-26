import threading
from concurrent.futures import ThreadPoolExecutor

from .safe import report

_pool = None
_lock = threading.Lock()


def run(part, fn, *args):
    global _pool

    def work():
        try:
            return fn(*args)
        except Exception:
            report(part)

    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="fwmCore")
        return _pool.submit(work)


def shutdown():
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.shutdown(wait=False)
