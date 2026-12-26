from java import jarray, jboolean, jbyte, jchar, jdouble, jfloat, jint, jlong, jshort
import hook_utils

from java.chaquopy import JavaClass
from java.lang import Class as JClass, NoSuchFieldException, Object
from java.lang.reflect import Field, Method
from de.robv.android.xposed import XposedBridge

from .hooks import Reflection, to_java_class
from .logs import hu_logger


class ReflectionError(Exception):
    pass


class Mirror:
    __slots__ = ("obj",)
    java_class = None

    def __init_subclass__(cls, java=None, **kwargs):
        super().__init_subclass__(**kwargs)
        if java is not None:
            cls.java_class = java

    def __init__(self, obj):
        object.__setattr__(self, "obj", unwrap(obj))

    def __getattr__(self, name):
        if name == "obj" or name.startswith("__"):
            raise AttributeError(name)
        return getattr(self.obj, name)

    def __setattr__(self, name, value):
        if name == "obj" or isinstance(find_class_attribute(type(self), name), (field, method)):
            object.__setattr__(self, name, value)
        else:
            setattr(self.obj, name, value)

    def __eq__(self, other):
        if isinstance(other, Mirror):
            return self.obj == other.obj
        return NotImplemented

    def __hash__(self):
        return hash(self.obj)

    def __repr__(self):
        return f"{type(self).__name__}({self.obj!r})"


class field:
    def __init__(self, java_name: str | None = None, *, static: bool = False):
        self.java_name = java_name
        self.static = static
        self.resolved: dict[type, tuple[Field, str]] = {}
        self.missing: dict[type, str] = {}

    def __set_name__(self, owner, name):
        if self.java_name is None:
            self.java_name = name

    def __get__(self, instance, owner):
        if instance is None and not self.static:
            return self
        return self.resolve(owner)[0].get(None if self.static else instance.obj)

    def __set__(self, instance, value):
        java_field, type_name = self.resolve(type(instance))
        set_field_value(java_field, type_name, None if self.static else instance.obj, value)

    def resolve(self, owner) -> tuple[Field, str]:
        resolved = self.resolved.get(owner)
        if resolved is not None:
            return resolved
        if owner in self.missing:
            raise ReflectionError(self.missing[owner])
        clazz = java_class_of(owner)
        java_field = find_field(clazz, self.java_name)
        if java_field is None:
            message = self.missing[owner] = f"Field '{self.java_name}' was not found in '{clazz.getName()}' or its superclasses."
            hu_logger.error(message)
            raise ReflectionError(message)
        resolved = self.resolved[owner] = (java_field, java_field.getType().getName())
        return resolved


class method:
    def __init__(self, java_name: str | None = None, *, args: int | None = None, types: tuple | list | None = None):
        self.java_name = java_name
        self.args_count = args
        self.types = types
        self.owner = None
        self.resolved: dict[type, tuple[Method, tuple[str, ...]]] = {}
        self.missing: dict[type, str] = {}

    def __set_name__(self, owner, name):
        self.owner = owner
        if self.java_name is None:
            self.java_name = name

    def __get__(self, instance, owner):
        if instance is None:
            return self
        return BoundMethod(*self.resolve(owner), instance.obj)

    @property
    def member(self) -> Method:
        return self.resolve(self.owner)[0]

    def resolve(self, owner) -> tuple[Method, tuple[str, ...]]:
        resolved = self.resolved.get(owner)
        if resolved is not None:
            return resolved
        if owner in self.missing:
            raise ReflectionError(self.missing[owner])
        clazz = java_class_of(owner)
        java_method = find_method(clazz, self.java_name, self.args_count, self.types)
        if java_method is None:
            message = self.missing[owner] = f"Method '{self.java_name}' was not found in '{clazz.getName()}' or its superclasses."
            raise ReflectionError(message)
        resolved = self.resolved[owner] = (java_method, tuple(i.getName() for i in java_method.getParameterTypes()))
        return resolved


class BoundMethod:
    __slots__ = ("member", "types", "obj")

    def __init__(self, member: Method, types: tuple[str, ...], obj):
        self.member = member
        self.types = types
        self.obj = obj

    def __call__(self, *args):
        return self.member.invoke(self.obj, *box_args(self.types, args))

    def original(self, *args):
        return XposedBridge.invokeOriginalMethod(self.member, self.obj, jarray(Object)(box_args(self.types, args)))


class Private:
    __slots__ = ("obj",)

    def __init__(self, obj):
        object.__setattr__(self, "obj", unwrap(obj))

    def __getattr__(self, name):
        if name == "obj" or name.startswith("__"):
            raise AttributeError(name)
        return runtime_field(self.obj, name)[0].get(self.obj)

    def __setattr__(self, name, value):
        java_field, type_name = runtime_field(self.obj, name)
        set_field_value(java_field, type_name, self.obj, value)

    def __repr__(self):
        return f"Private({self.obj!r})"


def unwrap(value):
    return value.obj if isinstance(value, (Mirror, Private)) else value


def find_class_attribute(cls: type, name: str):
    for klass in cls.__mro__:
        if name in klass.__dict__:
            return klass.__dict__[name]
    return None


def set_field_value(java_field: Field, type_name: str, obj, value):
    value = unwrap(value)
    setter = PRIMITIVE_SETTERS.get(type_name)
    if setter is not None:
        getattr(java_field, setter)(obj, value)
    else:
        java_field.set(obj, box_value(type_name, value))


def java_class_of(owner) -> JClass:
    clazz = owner.java_class
    if clazz is None:
        raise ReflectionError(f"Mirror '{owner.__name__}' has no Java class: declare it with 'java='.")
    if not isinstance(clazz, JClass):
        clazz = resolve_class(clazz)
        owner.java_class = clazz
    return clazz


def resolve_class(target) -> JClass:
    if isinstance(target, type) and issubclass(target, Mirror):
        return java_class_of(target)
    if isinstance(target, JClass):
        return target
    if isinstance(target, str):
        found = hook_utils.find_class(target)
        if found is None:
            raise ReflectionError(f"Class '{target}' was not found.")
        target = found
    if isinstance(target, JavaClass) and (clazz := to_java_class(target)) is not None:
        return clazz
    raise ReflectionError(f"Cannot resolve a Java class from {target!r}.")


def find_field(clazz: JClass, name: str) -> Field | None:
    current = clazz
    while current is not None:
        try:
            java_field = current.getDeclaredField(name)
        except NoSuchFieldException:
            current = current.getSuperclass()
            continue
        java_field.setAccessible(True)
        return java_field
    return None


def find_method(clazz: JClass, name: str, args_count: int | None = None, types: tuple | list | None = None) -> Method | None:
    if types is not None:
        return Reflection.find_method_by_args(clazz, name, [resolve_class(i) for i in types])
    if args_count is not None:
        return Reflection.find_method_by_args_count(clazz, name, args_count)
    return Reflection.find_max_args_method(clazz, name)


def runtime_field(obj, name: str) -> tuple[Field, str]:
    clazz = obj.getClass()
    key = (clazz, name)
    if key in runtime_fields:
        resolved = runtime_fields[key]
    else:
        java_field = find_field(clazz, name)
        resolved = runtime_fields[key] = None if java_field is None else (java_field, java_field.getType().getName())
    if resolved is None:
        raise ReflectionError(f"Field '{name}' was not found in '{clazz.getName()}' or its superclasses.")
    return resolved


def box_args(types: tuple[str, ...], args: tuple) -> list:
    return [box_value(types[i], unwrap(arg)) if i < len(types) else unwrap(arg) for i, arg in enumerate(args)]


def box_value(type_name: str, value):
    wrapper = JAVA_WRAPPERS.get(type_name)
    if wrapper is not None and isinstance(value, (bool, int, float, str)):
        return wrapper(value)
    return value


PRIMITIVE_SETTERS = {
    "int": "setInt",
    "long": "setLong",
    "boolean": "setBoolean",
    "float": "setFloat",
    "double": "setDouble",
    "short": "setShort",
    "byte": "setByte",
    "char": "setChar",
}
JAVA_WRAPPERS = {
    "int": jint, "java.lang.Integer": jint,
    "long": jlong, "java.lang.Long": jlong,
    "boolean": jboolean, "java.lang.Boolean": jboolean,
    "float": jfloat, "java.lang.Float": jfloat,
    "double": jdouble, "java.lang.Double": jdouble,
    "short": jshort, "java.lang.Short": jshort,
    "byte": jbyte, "java.lang.Byte": jbyte,
    "char": jchar, "java.lang.Character": jchar,
}
runtime_fields: dict[tuple, tuple[Field, str] | None] = {}