from typing import Callable, Any, Iterable

from java import dynamic_proxy, jint
from java.util import ArrayList
from java.lang import Runnable as JRunnable
from java.lang.reflect import Method, Constructor
from android.os import Bundle
from org.telegram.messenger import Utilities

from .deprecation import deprecate, warn_deprecated
from .logs import logger


class SingletonMeta(type):
    instances = {}

    def __call__(cls, *args, **kwargs):
        warn_deprecated("SingletonMeta", "a module-level instance")
        if cls not in cls.instances:
            instance = super().__call__(*args, **kwargs)
            cls.instances[cls] = instance
        return cls.instances[cls]


class Callback1(dynamic_proxy(Utilities.Callback)):
    def __init__(self, fn: Callable[[Any], None]):
        super().__init__()
        self.fn = fn

    def run(self, arg):
        try:
            self.fn(arg)
        except Exception:
            logger.error("Error in Callback1.", exc_info=True)


def arraylist_to_list(j_array_list: ArrayList | None) -> list | None:
    if j_array_list is None:
        return None
    return list(j_array_list.toArray())


@deprecate("iterable_to_arraylist")
def list_to_arraylist(python_list: list | None, int_auto_convert=True):
    return iterable_to_arraylist(python_list, int_auto_convert)


def iterable_to_arraylist(iterable: Iterable[Any] | None, int_auto_convert=True) -> ArrayList | None:
    if iterable is None:
        return None

    arraylist = ArrayList()
    for obj in list(iterable):
        if int_auto_convert and isinstance(obj, int) and not isinstance(obj, bool):
            try:
                arraylist.add(jint(obj))
                continue
            except OverflowError:
                pass
        arraylist.add(obj)

    return arraylist


class PyRunnable(dynamic_proxy(JRunnable)):
    def __init__(self, fn: Callable[[Any], None]):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.fn()
        except Exception:
            logger.error("Error in PyRunnable:", exc_info=True)


def create_bundle(args: dict[str, bool | int | str | float]) -> Bundle:
    bundle = Bundle()
    methods = {
        int: bundle.putInt,
        bool: bundle.putBoolean,
        str: bundle.putString,
        float: bundle.putFloat,
    }

    for k, v in args.items():
        if type(v) is int and not -2 ** 31 <= v < 2 ** 31:
            bundle.putLong(k, v)
        elif method := methods.get(type(v), None):
            method(k, v)
        else:
            logger.warning(f"Bundle value '{k}' of type '{type(v).__name__}' is not supported and was skipped.")
    return bundle


def get_type_name(obj) -> str:
    return type(obj).__name__


def get_reflection_member_name(member: Method | Constructor) -> str:
    if isinstance(member, Method):
        return member.getName()
    elif isinstance(member, Constructor):
        return f"{member.getDeclaringClass().getName()} ({member.getParameterCount()} args)"
    return "unknown"
