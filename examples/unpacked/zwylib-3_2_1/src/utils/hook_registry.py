import threading
from typing import Any, Callable

from java.chaquopy import JavaClass
from java.lang import Class as JClass
from java.lang.reflect import Member
from de.robv.android.xposed import XC_MethodHook, XposedBridge

from .hooks import Hooks, get_hook_owner, wrap_hook_callback
from .java_utils import get_type_name
from .logs import hu_logger
from .mirror import Mirror, ReflectionError, method, find_method, resolve_class


class HookCall:
    __slots__ = ("raw", "this")

    def __init__(self, raw: XC_MethodHook.MethodHookParam, mirror: type[Mirror] | None = None):
        self.raw = raw
        this = raw.thisObject
        self.this = mirror(this) if mirror is not None and this is not None else this

    @property
    def args(self):
        return self.raw.args

    def arg(self, index: int, cls=None):
        value = self.raw.args[index]
        return value if cls is None or isinstance(value, cls) else None

    @property
    def result(self):
        return self.raw.getResult()

    @result.setter
    def result(self, value):
        self.raw.setResult(value)

    @property
    def throwable(self):
        return self.raw.getThrowable()

    @throwable.setter
    def throwable(self, value):
        self.raw.setThrowable(value)

    @property
    def member(self) -> Member:
        return self.raw.method


class Scope:
    def __init__(self, target):
        check_target(target)
        self.target = target
        self.depths: dict[int, int] = {}
        self.unhooks: list[XC_MethodHook.Unhook] = []

    def __call__(self) -> bool:
        return self.depth > 0

    @property
    def depth(self) -> int:
        return self.depths.get(threading.get_ident(), 0)

    def enter(self, param):
        thread = threading.get_ident()
        self.depths[thread] = self.depths.get(thread, 0) + 1

    def exit(self, param):
        thread = threading.get_ident()
        depth = self.depths.get(thread, 0) - 1
        if depth > 0:
            self.depths[thread] = depth
        else:
            self.depths.pop(thread, None)


class HookSpec:
    __slots__ = ("kind", "target", "callback", "when", "unhooks")

    def __init__(self, kind: str, target, callback: Callable[[HookCall], Any], when: Callable[[], bool] | None):
        self.kind = kind
        self.target = target
        self.callback = callback
        self.when = when
        self.unhooks: list[XC_MethodHook.Unhook] = []

    @property
    def key(self) -> tuple:
        return (
            self.kind, target_key(self.target),
            getattr(self.callback, "__module__", None), getattr(self.callback, "__qualname__", id(self.callback))
        )


class HookRegistry:
    def __init__(self, plugin_id: str):
        self.plugin_id = plugin_id
        self.specs: dict[tuple, HookSpec] = {}
        self.scopes: dict[tuple, Scope] = {}
        self.installed = False
        self.lock = threading.RLock()

    def register(self, kind: str, target, when: Callable[[], bool] | None = None):
        if kind == "init":
            resolve_class_target(target, lazy=True)
        else:
            check_target(target)
        if when is not None and not callable(when):
            raise TypeError(f"'when' must be callable, got {get_type_name(when)}")

        def decorator(callback: Callable[[HookCall], Any]):
            if not callable(callback):
                raise TypeError(f"Hook callback must be callable, got {get_type_name(callback)}")
            spec = HookSpec(kind, target, callback, when)
            with self.lock:
                if (previous := self.specs.pop(spec.key, None)) is not None:
                    self.unhook_all(previous.unhooks)
                self.specs[spec.key] = spec
                if self.installed:
                    self.install_spec(spec)
            return callback
        return decorator

    def scope(self, target) -> Scope:
        check_target(target)
        key = target_key(target)
        with self.lock:
            scope = self.scopes.get(key)
            if scope is None:
                scope = self.scopes[key] = Scope(target)
                if self.installed:
                    self.install_scope(scope)
            return scope

    def install(self) -> int:
        with self.lock:
            self.uninstall()
            self.installed = True
            for scope in self.scopes.values():
                self.install_scope(scope)
            return sum(self.install_spec(spec) for spec in self.specs.values())

    def uninstall(self):
        with self.lock:
            self.installed = False
            for item in (*self.scopes.values(), *self.specs.values()):
                self.unhook_all(item.unhooks)

    def unhook_all(self, unhooks: list[XC_MethodHook.Unhook]):
        while unhooks:
            Hooks.unhook(unhooks.pop(), self.plugin_id)

    def install_scope(self, scope: Scope) -> bool:
        try:
            member, _ = resolve_target(scope.target)
        except ReflectionError as e:
            hu_logger.warning(f"Scope of '{self.plugin_id}' was not installed: {e}")
            return False
        return remember(scope.unhooks, Hooks.hook(self.plugin_id, member, before=scope.enter, after=scope.exit))

    def install_spec(self, spec: HookSpec) -> bool:
        try:
            if spec.kind == "init":
                return self.install_init(spec)
            member, mirror = resolve_target(spec.target)
        except ReflectionError as e:
            hu_logger.warning(f"Hook of '{self.plugin_id}' was not installed: {e}")
            return False

        callback = make_callback(spec, mirror)
        if spec.kind == "before":
            unhook = Hooks.hook_before(member, callback, owner=self.plugin_id)
        elif spec.kind == "after":
            unhook = Hooks.hook_after(member, callback, owner=self.plugin_id)
        else:
            unhook = Hooks.hook_replace(member, callback, owner=self.plugin_id)
        return remember(spec.unhooks, unhook)

    def install_init(self, spec: HookSpec) -> bool:
        clazz, mirror = resolve_class_target(spec.target)
        constructors = clazz.getDeclaredConstructors()
        if not constructors:
            raise ReflectionError(f"'{clazz.getName()}' has no constructors.")
        if (plugin := get_hook_owner(self.plugin_id)) is None:
            return False
        unhooks = plugin.hook_all_constructors(clazz, after=wrap_hook_callback(constructors[0], make_callback(spec, mirror)))
        return sum(remember(spec.unhooks, unhook) for unhook in unhooks or []) > 0


def remember(unhooks: list[XC_MethodHook.Unhook], unhook: XC_MethodHook.Unhook | None) -> bool:
    if unhook is None:
        return False
    unhooks.append(unhook)
    return True


def target_key(target) -> tuple:
    if isinstance(target, method):
        owner = target.owner
        return ("method", getattr(owner, "__module__", None), getattr(owner, "__qualname__", None),
                target.java_name, target.args_count, str(target.types))
    if isinstance(target, Member):
        return ("member", str(target.toGenericString()))
    if isinstance(target, type) and issubclass(target, Mirror):
        return ("mirror", target.__module__, target.__qualname__)
    if isinstance(target, tuple):
        return ("tuple", *(f"{i.__module__}.{i.__qualname__}" if isinstance(i, type) else str(i) for i in target))
    return ("class", str(target))


def check_target(target):
    if isinstance(target, (method, Member)):
        return
    if isinstance(target, tuple) and len(target) in (2, 3) and isinstance(target[1], str):
        return
    raise TypeError(
        f"Hook target must be a Member, a mirror method or a (class, name[, args count]) tuple, got {get_type_name(target)}"
    )


def resolve_target(target) -> tuple[Member, type[Mirror] | None]:
    if isinstance(target, method):
        owner = target.owner
        return target.member, owner if isinstance(owner, type) and issubclass(owner, Mirror) else None
    if isinstance(target, Member):
        return target, None

    clazz = resolve_class(target[0])
    args_count = target[2] if len(target) == 3 else None
    member = find_method(clazz, target[1], args_count)
    if member is None:
        raise ReflectionError(f"Method '{target[1]}' was not found in '{clazz.getName()}' or its superclasses.")
    mirror = target[0] if isinstance(target[0], type) and issubclass(target[0], Mirror) else None
    return member, mirror


def resolve_class_target(target, lazy: bool = False):
    mirror = target if isinstance(target, type) and issubclass(target, Mirror) else None
    if lazy:
        if mirror is None and not isinstance(target, (str, JClass, JavaClass)):
            raise TypeError(f"Constructor hook target must be a class, a class name or a Mirror, got {get_type_name(target)}")
        return None, mirror
    return resolve_class(target), mirror


def make_callback(spec: HookSpec, mirror: type[Mirror] | None) -> Callable[[XC_MethodHook.MethodHookParam], Any]:
    def hook_callback(param):
        if spec.when is not None and not spec.when():
            if spec.kind == "replace":
                return XposedBridge.invokeOriginalMethod(param.method, param.thisObject, param.args)
            return None
        return spec.callback(HookCall(param, mirror))
    return hook_callback