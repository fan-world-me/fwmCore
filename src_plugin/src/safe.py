import functools
import time
import traceback
from collections import deque

reports = deque(maxlen=20)


def report(part):
    reports.append(f"{time.strftime('%F %T')} [{part}]\n{traceback.format_exc()}")


def guard(part, fallback=None):
    def wrap(func):
        @functools.wraps(func)
        def inner(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception:
                report(part)
                return fallback() if fallback else None
        return inner
    return wrap
