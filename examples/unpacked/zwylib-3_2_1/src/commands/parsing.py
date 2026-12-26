import ast
import types
import inspect
from dataclasses import dataclass
from typing import Optional, Any, Union

from typing_extensions import get_origin, get_args

from base_plugin import HookResult

from ..utils.logs import cmd_logger
from .constants import ALLOWED_ARG_TYPES, ALLOWED_ORIGIN
from .errors import CannotCastError, WrongArgumentAmountError


def is_allowed_type(arg_type):
    """
    Check if the argument type is supported, including Optional and Union types with NoneType.

    :param arg_type: The type to check.
    :returns: True if the type is supported, False otherwise.
    """
    if arg_type in ALLOWED_ARG_TYPES:
        return True

    if arg_type is type(None):
        return True

    origin = get_origin(arg_type)
    if origin in ALLOWED_ORIGIN or is_union_origin(origin):
        return all(is_allowed_type(t) for t in get_args(arg_type))
    return False


def is_union_origin(origin) -> bool:
    return origin is Union or origin is types.UnionType


@dataclass
class ArgSpec:
    name: str
    annotation: Any
    kind: inspect._ParameterKind
    default: Any = inspect.Parameter.empty
    is_optional: bool = False

    @classmethod
    def from_parameter(cls, param: inspect.Parameter) -> "ArgSpec":
        annotation = param.annotation if param.annotation != inspect.Parameter.empty else Any
        is_optional = is_union_origin(get_origin(annotation)) and type(None) in get_args(annotation)
        return cls(
            name=param.name,
            annotation=annotation,
            kind=param.kind,
            default=param.default,
            is_optional=is_optional
        )


def parse_args(raw_args: list[str], command_args: list[ArgSpec]) -> tuple[Any, ...]:
    """
    Parses a list of raw argument strings into typed arguments based on the command's argument specifications.

    :param raw_args: List of raw argument strings.
    :param command_args: List of ArgSpec describing the expected arguments.
    :returns: Tuple of parsed arguments.
    :raises WrongArgumentAmountError: If the number of provided arguments is incorrect.
    :raises CannotCastError: If an argument cannot be cast to the expected type.
    """

    out: list[Any] = []
    required_arg_count = sum(
        1 for arg in command_args
        if not arg.is_optional and arg.default == inspect.Parameter.empty and arg.kind != inspect.Parameter.VAR_POSITIONAL
    )
    is_variadic = any(arg.kind == inspect.Parameter.VAR_POSITIONAL for arg in command_args)

    if not is_variadic and len(raw_args) > len(command_args):
        raise WrongArgumentAmountError(f"Expected at most {len(command_args)} arguments, got {len(raw_args)}.")
    if len(raw_args) < required_arg_count:
        raise WrongArgumentAmountError(f"Expected at least {required_arg_count} arguments, got {len(raw_args)}.")

    for i, cmd_arg in enumerate(command_args):
        if cmd_arg.kind == inspect.Parameter.VAR_POSITIONAL:
            variadic_args = raw_args[i:] if i < len(raw_args) else []
            if not variadic_args:
                cmd_logger.debug("No variadic arguments provided for", cmd_arg.name)
                break

            for arg in variadic_args:
                out.append(smart_cast(arg, cmd_arg.annotation))
            break
        elif i < len(raw_args):
            out.append(smart_cast(raw_args[i], cmd_arg.annotation))
        elif cmd_arg.default != inspect.Parameter.empty:
            out.append(cmd_arg.default)
        elif cmd_arg.is_optional:
            out.append(None)
        else:
            raise WrongArgumentAmountError(f"Expected argument {i} of type {cmd_arg.annotation}, but none provided.")
    return tuple(out)


def smart_cast(arg: str, annotation):
    """
    Casts the string to the type specified in the annotation, including Optional and Union.
    :raises CannotCastError: If the string cannot be cast to any of the types in Union or the annotation is not supported.
    """

    origin = get_origin(annotation)
    args = get_args(annotation)

    if annotation in ALLOWED_ARG_TYPES:
        try:
            return cast_arg(arg, annotation)
        except CannotCastError:
            raise
        except Exception:
            raise CannotCastError(f"Could not cast '{arg}' to {type_name(annotation)}")
    elif is_union_origin(origin):
        for possible_type in args:
            if possible_type == type(None):
                continue
            try:
                return cast_arg(arg, possible_type)
            except Exception:
                continue
        raise CannotCastError(f"Could not cast '{arg}' to any of: {', '.join(type_name(i) for i in args if i is not type(None))}")
    raise CannotCastError(f"Unsupported annotation: {annotation}")


def cast_arg(arg: str, target_type: type):
    """
    Just casts a string to the target type.
    :raises CannotCastError: If the string cannot be cast to the target type.
    """

    if target_type == str or target_type == Any:
        return arg
    elif target_type == int:
        return int(arg)
    elif target_type == float:
        return float(arg)
    elif target_type == bool:
        if arg.lower() in BOOL_TRUE:
            return True
        elif arg.lower() in BOOL_FALSE:
            return False
        else:
            raise CannotCastError(f"Cannot cast '{arg}' to bool, expected one of: {', '.join(BOOL_TRUE + BOOL_FALSE)}")
    else:
        raise CannotCastError(f"Unsupported target type: {target_type}")


def type_name(annotation) -> str:
    return getattr(annotation, "__name__", None) or str(annotation)


def resolve_annotation(annotation):
    if not isinstance(annotation, str):
        return annotation
    try:
        return resolve_annotation_node(ast.parse(annotation, mode="eval").body)
    except (SyntaxError, ValueError, TypeError):
        cmd_logger.debug("Could not resolve annotation", repr(annotation))
        return annotation


def resolve_annotation_node(node: ast.AST):
    if isinstance(node, ast.Constant) and node.value is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return resolve_annotation_node(ast.parse(node.value, mode="eval").body)
    if isinstance(node, ast.Name) and node.id in ANNOTATION_NAMES:
        return ANNOTATION_NAMES[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return Union[resolve_annotation_node(node.left), resolve_annotation_node(node.right)]
    if isinstance(node, ast.Subscript):
        base = resolve_annotation_node(node.value)
        items = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        args = tuple(resolve_annotation_node(item) for item in items)
        return base[args if len(args) > 1 else args[0]]
    raise ValueError(f"Unsupported annotation: {ast.dump(node)}")


ANNOTATION_NAMES = {
    "str": str, "int": int, "float": float, "bool": bool, "None": None,
    "Any": Any, "Optional": Optional, "Union": Union, "HookResult": HookResult,
}
BOOL_TRUE = ("true", "1", "yes", "on")
BOOL_FALSE = ("false", "0", "no", "off")
