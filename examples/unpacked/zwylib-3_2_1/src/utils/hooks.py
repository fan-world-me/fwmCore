import asyncio
from typing import Callable, Any

from base_plugin import XposedHook, MethodReplacement, BasePlugin
from elyxcore._plugin_engine import ElyxEngine
import hook_utils

from java.chaquopy import JavaClass
from java.lang import Class as JClass
from java.lang.reflect import Member, Method
from com.exteragram.messenger.plugins import PluginsController
from de.robv.android.xposed import XC_MethodHook

from ..core.meta import __id__, get_plugin_id_from_stack
from .async_tools import async_manager
from .constants import PYTHON_ENGINE_KEY
from .deprecation import deprecate, facade_class
from .java_utils import get_type_name, get_reflection_member_name
from .logs import hu_logger


class HookError(Exception):
    pass


class HookOwnerNotFoundError(HookError):
    pass


class HookNotActiveError(HookError):
    pass


def wrap_hook_callback(
        member: Member,
        callback: Callable[[XC_MethodHook.MethodHookParam], None]
) -> Callable[[XC_MethodHook.MethodHookParam], None]:
    def wrapped_hook_callback(param):
        try:
            result = callback(param)
            if asyncio.iscoroutine(result):
                return async_manager.submit(result)
            return result
        except Exception:
            hu_logger.error(f"Error in the '{get_reflection_member_name(member)}' hook callback:", exc_info=True)
            return None
    return wrapped_hook_callback


def get_hook_owner(plugin_id: str) -> BasePlugin | None:
    python_engine = PluginsController.getInstance().getEngines().get(PYTHON_ENGINE_KEY)
    plugin = python_engine.pluginInstances.get(plugin_id) if python_engine is not None else None
    if plugin is None:
        elyx_engine = ElyxEngine.instance
        plugin = elyx_engine.plugins_instances.get(plugin_id) if elyx_engine is not None else None
    if plugin is None:
        hu_logger.warning(f"Cannot find the plugin instance '{plugin_id}' to hook for.")
    return plugin


def to_java_class(clazz: JClass | JavaClass) -> JClass | None:
    if not clazz or not isinstance(clazz, (JClass, JavaClass)):
        hu_logger.warning(f"Error: got {get_type_name(clazz)} instead of Class object")
        return None
    return clazz.getClass() if isinstance(clazz, JavaClass) else clazz


def find_methods(clazz: JClass, method_name: str, predicate: Callable[[Method], bool]) -> list[Method]:
    current_class = clazz
    while current_class is not None:
        found = [i for i in current_class.getDeclaredMethods() if i.getName() == method_name and predicate(i)]
        if found:
            return sorted(found, key=lambda i: str(i.toGenericString()))
        current_class = current_class.getSuperclass()
    return []


def cached_method(cache_key: tuple, finder: Callable[[], Method | None]) -> Method | None:
    method = method_cache.get(cache_key)
    if method is None:
        method = finder()
        if method is not None:
            method.setAccessible(True)
            method_cache[cache_key] = method
    return method


class Hooks:
    @classmethod
    def hook_before(cls, member: Member, callback: Callable[[XC_MethodHook.MethodHookParam], None], **kwargs):
        if not check_hook_args(member, callback, kwargs.get("raise_errors", False)):
            return None

        kwargs.pop("before", None)
        return cls.hook(
            plugin_id=kwargs.pop("owner", None) or get_plugin_id_from_stack(__id__),
            method_or_constructor=member,
            before=wrap_hook_callback(member, callback),
            **kwargs
        )

    @classmethod
    def hook(
            cls,
            plugin_id: str,
            method_or_constructor: Member,
            xposed_hook: Any | None = None,
            priority: int | None = None,
            *,
            before: Callable | None = None,
            after: Callable | None = None,
            before_filters: list[Any] | None = None,
            after_filters: list[Any] | None = None,
            raise_errors: bool = False
    ) -> XC_MethodHook.Unhook | None:
        if xposed_hook is None and before is None and after is None:
            raise TypeError("xposed_hook or before or after cannot be None")

        if (plugin := get_hook_owner(plugin_id)) is None:
            if raise_errors:
                raise HookOwnerNotFoundError(f"Plugin instance '{plugin_id}' was not found.")
            return None

        unhook = plugin.hook_method(
            method_or_constructor, xposed_hook, priority,
            before=before, after=after, before_filters=before_filters, after_filters=after_filters
        )
        if unhook is None and raise_errors:
            raise HookNotActiveError(
                f"'{get_reflection_member_name(method_or_constructor)}' was not hooked: "
                f"plugin '{plugin_id}' is not active (not loaded yet, unloaded or plugins safe mode)."
            )
        return unhook

    @classmethod
    def unhook(cls, unhook: XC_MethodHook.Unhook, plugin_id: str | None = None):
        plugin_id = plugin_id or get_plugin_id_from_stack(__id__)
        if (plugin := get_hook_owner(plugin_id)) is not None:
            plugin.unhook_method(unhook)

    @classmethod
    def hook_after(cls, member: Member, callback: Callable[[XC_MethodHook.MethodHookParam], None], **kwargs):
        if not check_hook_args(member, callback, kwargs.get("raise_errors", False)):
            return None

        kwargs.pop("after", None)
        return cls.hook(
            plugin_id=kwargs.pop("owner", None) or get_plugin_id_from_stack(__id__),
            method_or_constructor=member,
            after=wrap_hook_callback(member, callback),
            **kwargs
        )

    @classmethod
    def hook_replace(cls, member: Member, callback: Callable[[XC_MethodHook.MethodHookParam], None], **kwargs):
        if not check_hook_args(member, callback, kwargs.get("raise_errors", False)):
            return None

        kwargs.pop("xposed_hook", None)
        return cls.hook(
            plugin_id=kwargs.pop("owner", None) or get_plugin_id_from_stack(__id__),
            method_or_constructor=member,
            xposed_hook=ReplaceHook(wrap_hook_callback(member, callback)),
            **kwargs
        )


class Reflection:
    get_private_field = staticmethod(hook_utils.get_private_field)

    @classmethod
    def find_method_by_args_count(cls, clazz: JClass | JavaClass, method_name: str, args_count: int = 0) -> Method | None:
        if (clazz := to_java_class(clazz)) is None:
            return None

        method = cached_method(
            (clazz, method_name, "count", args_count),
            lambda: next(iter(find_methods(clazz, method_name, lambda i: i.getParameterCount() == args_count)), None)
        )
        if not method:
            hu_logger.warning(f"Cannot find method '{method_name}' for class '{clazz.getName()}' ({args_count} args).")
        return method

    @classmethod
    def find_method_by_args(cls, clazz: JClass | JavaClass, method_name: str, python_arg_types: list[JClass]) -> Method | None:
        if (clazz := to_java_class(clazz)) is None:
            return None

        def do_args_types_match(method: Method) -> bool:
            java_arg_types = list(method.getParameterTypes())
            return len(java_arg_types) == len(python_arg_types) and all(
                j_arg == py_arg for py_arg, j_arg in zip(python_arg_types, java_arg_types)
            )

        method = cached_method(
            (clazz, method_name, "types", tuple(str(i) for i in python_arg_types)),
            lambda: next(iter(find_methods(clazz, method_name, do_args_types_match)), None)
        )
        if not method:
            hu_logger.warning(f"Cannot find method '{method_name}' for class '{clazz.getName()}' ({python_arg_types}).")
        return method

    @classmethod
    def find_max_args_method(cls, clazz: JClass | JavaClass, method_name: str):
        if (clazz := to_java_class(clazz)) is None:
            return None

        method = cached_method(
            (clazz, method_name, "max"),
            lambda: max(find_methods(clazz, method_name, lambda i: True), key=lambda i: i.getParameterCount(), default=None)
        )
        if not method:
            hu_logger.warning(f"Cannot find method '{method_name}' for class '{clazz.getName()}'.")
        return method


def check_hook_args(member, callback, raise_errors: bool) -> bool:
    if not isinstance(member, Member):
        message = f"Invalid 'member' parameter: expected Member instance, got {get_type_name(member)}"
    elif not callable(callback):
        message = f"Invalid 'callback' parameter: expected callable, got {get_type_name(callback)}"
    else:
        return True

    if raise_errors:
        raise TypeError(message)
    hu_logger.warning(message)
    return False


class ReplaceHook(MethodReplacement):
    def __init__(self, callback: Callable[[XC_MethodHook.MethodHookParam], Any]):
        self.callback = callback

    def replace_hooked_method(self, param):
        return self.callback(param)


HookUtils = facade_class("HookUtils", {
    **{name: Hooks for name in ("hook", "unhook", "hook_before", "hook_after", "hook_replace")},
    **{name: Reflection for name in ("get_private_field", "find_method_by_args_count", "find_method_by_args", "find_max_args_method")},
})


@deprecate("Reflection.find_max_args_method() and Hooks.hook()")
def hook_max_args_method(clazz: JClass, method_name: str, hook_instance: XposedHook):
    method = Reflection.find_max_args_method(clazz, method_name)
    if not method:
        hu_logger.warning(f"Failed to hook {method_name}.")
        return

    Hooks.hook(
        get_plugin_id_from_stack(__id__),
        method, hook_instance
    )


method_cache: dict[tuple, Method] = {}
