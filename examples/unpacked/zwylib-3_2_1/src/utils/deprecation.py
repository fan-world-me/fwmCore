import functools
import threading
from typing import Callable, TypeVar

from typing_extensions import deprecated

from ..core.meta import __id__, get_plugin_id_from_stack
from .logs import logger


def warn_deprecated(old_name: str, replacement: str):
    plugin_id = get_plugin_id_from_stack(__id__)
    key = (old_name, plugin_id)
    with warned_lock:
        if key in warned:
            return
        warned.add(key)
    logger.warning(f"'{plugin_id}' uses deprecated {old_name}, use {replacement} instead. It will be removed in {REMOVAL_VERSION}.")


def facade_class(name: str, targets: dict[str, type]) -> type:
    return FacadeMeta(name, (), {"facade_targets": dict(targets), "__doc__": f"Deprecated facade, removed in {REMOVAL_VERSION}."})


class FacadeMeta(type):
    def __getattr__(cls, attr: str):
        targets = type.__getattribute__(cls, "facade_targets")
        if attr not in targets:
            raise AttributeError(f"type object '{cls.__name__}' has no attribute '{attr}'")
        target = targets[attr]
        if target.__name__ == attr:
            warn_deprecated(f"{cls.__name__}.{attr}", attr)
            return target
        warn_deprecated(f"{cls.__name__}.{attr}", f"{target.__name__}.{attr}")
        return getattr(target, attr)

    def __dir__(cls):
        return sorted(type.__getattribute__(cls, "facade_targets"))


F = TypeVar("F", bound=Callable)


def deprecate(replacement: str, name: str | None = None) -> Callable[[F], F]:
    def decorator(func: F) -> F:
        old_name = name or func.__qualname__

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            warn_deprecated(old_name, replacement)
            return func(*args, **kwargs)

        return deprecated(f"{old_name} is deprecated, use {replacement} instead.", category=None)(wrapper)

    return decorator


REMOVAL_VERSION = "4.0.0"
warned: set[tuple[str, str]] = set()
warned_lock = threading.Lock()
