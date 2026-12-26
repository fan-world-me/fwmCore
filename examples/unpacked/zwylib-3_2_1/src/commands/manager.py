import shlex
import inspect
from dataclasses import dataclass, field
from typing import Callable, Any

from typing_extensions import get_origin

from base_plugin import HookResult, HookStrategy

from ..core.companion import companion
from ..core.locales import L
from ..core.meta import __id__, get_plugin_id_from_stack
from ..ui.bulletin import bulletin
from ..utils.async_tools import async_manager
from ..utils.cache import JsonCacheFile
from ..utils.deprecation import deprecate
from ..utils.logs import cmd_logger
from ..utils.plugin import PluginRegistry
from .constants import DEFAULT_COMMAND_PREFIX, ALLOWED_ARG_TYPES, ALLOWED_ORIGIN
from .errors import (
    CommandError,
    CannotCastError,
    WrongArgumentAmountError,
    MissingRequiredArgumentsError,
    MissingRequiredArguments,
    InvalidTypeError,
    show_command_exception,
)
from .parsing import (
    ArgSpec,
    resolve_annotation,
    is_allowed_type,
    cast_arg,
    smart_cast,
    parse_args,
)


def register_command(target: dict[str, "Command"], command: "Command", plugin_id: str, is_subcommand=False):
    log_prefix = f"Command {command.name}:" if is_subcommand else f"Dispatcher {plugin_id}:"
    cmd_type = "Subcommand" if is_subcommand else "Command"
    pending_commands = companion.module.pending_commands
    all_names = [command.name] + command.aliases

    for n in all_names:
        if not n:
            cmd_logger.error(f"{log_prefix} {cmd_type} name/alias cannot be empty.")
            return
        if " " in n:
            cmd_logger.error(f"{log_prefix} {cmd_type} name/alias ({n}) cannot contain spaces")
            return

    if command_manager.temporal and not is_subcommand:
        cmd_logger.debug(f"{log_prefix} {cmd_type} manager is not initialized, saving command to pending list.")
        if plugin_id not in pending_commands:
            pending_commands[plugin_id] = []

        existing_names = []
        for cmd in pending_commands[plugin_id]:
            existing_names.extend([cmd.name] + cmd.aliases)

        for n in all_names:
            if n in existing_names:
                cmd_logger.error(f"{log_prefix} {cmd_type} name/alias '{n}' is already in pending list.")
                return

        pending_commands[plugin_id].append(command)
        return

    for n in all_names:
        if n in target:
            cmd_logger.error(f"{log_prefix} {cmd_type} name/alias '{n}' is already registered.")
            return

    for n in all_names:
        target[n] = command
        cmd_logger.debug(log_prefix, "Registered", cmd_type.lower(), "key:", n)

    if not is_subcommand:
        warn_about_conflicts(plugin_id, all_names)


def warn_about_conflicts(plugin_id: str, names: list[str]):
    # noinspection PyProtectedMember
    dispatchers = command_manager.dispatchers
    own = dispatchers.get(plugin_id)
    if own is None:
        return

    for other in dispatchers.values():
        if other.plugin_id == plugin_id or other.prefix != own.prefix:
            continue
        conflicts = [n for n in names if n in other.listeners]
        if conflicts:
            cmd_logger.warning(
                f"Commands {conflicts} with prefix '{own.prefix}' of '{plugin_id}' conflict with '{other.plugin_id}'. "
                "The dispatcher with a higher priority wins."
            )


def cmd_utils_facade(func: Callable, old_name: str, new_name: str):
    return staticmethod(deprecate(new_name, name=f"_InternalCmdUtils.{old_name}()")(func))


@dataclass(eq=False)
class Command:
    func: Callable
    name: str
    aliases: list[str] = field(default_factory=list)
    args: list[ArgSpec] = field(default_factory=list)
    subcommands: dict[str, "Command"] = field(default_factory=dict)
    error_handler: Callable | None = None

    def __repr__(self):
        return f"{self.__class__.__name__}(name={self.name}, subs={list(self.subcommands.values())})"

    def stub_subcommand(self, name: str):
        sub_cmd = create_stub_command(name=name)
        register_command(
            target=self.subcommands,
            command=sub_cmd,
            plugin_id=self.name,
            is_subcommand=True
        )
        return sub_cmd

    def subcommand(self, name: str, aliases: list[str] = None):
        def decorator(func: Callable[[], None]):
            sub_cmd = create_command(func=func, name=name)
            if aliases:
                sub_cmd.aliases = aliases
            register_command(
                target=self.subcommands,
                command=sub_cmd,
                plugin_id=self.name,
                is_subcommand=True
            )
            return sub_cmd
        return decorator

    def register_error_handler(self, func: Callable[[Any, int, Exception], HookResult | None]):
        cmd_logger.info(f"Registering error handler for {self.name} command...")
        signature = inspect.signature(func)
        if len(signature.parameters) != 3:
            raise MissingRequiredArgumentsError("Error handler must have only 'param', 'account' and 'exception' arguments.")
        self.error_handler = func
        return func


def create_command(func: Callable, name: str) -> Command:
    signature = inspect.signature(func)
    parameters = [param.replace(annotation=resolve_annotation(param.annotation)) for param in signature.parameters.values()]
    return_type = resolve_annotation(signature.return_annotation)

    if len(parameters) < 2:
        raise MissingRequiredArgumentsError(
            "Command must have 'param' variable as first argument and 'account' variable as second argument"
        )

    args = [ArgSpec.from_parameter(param) for param in parameters]

    for index, arg in enumerate(args):
        if arg.kind == inspect.Parameter.VAR_POSITIONAL:
            origin_type = get_origin(arg.annotation) or arg.annotation
            if not is_allowed_type(origin_type):
                raise InvalidTypeError(
                    f"Variadic argument (index: {index}) type must be one of "
                    f"{*ALLOWED_ARG_TYPES, *ALLOWED_ORIGIN}, got {arg.annotation}"
                )
        elif not is_allowed_type(arg.annotation):
            raise InvalidTypeError(
                f"Command argument (index: {index}) signature must be one of "
                f"{*ALLOWED_ARG_TYPES, *ALLOWED_ORIGIN}, got {arg.annotation}"
            )

    is_async = inspect.iscoroutinefunction(func)
    if is_async:
        if return_type not in [inspect.Parameter.empty, None, type(None)]:
            raise InvalidTypeError(f"Async command function must return NoneType, got {return_type}")
    elif return_type != HookResult:
        return_type_name = "NoneType" if return_type == inspect.Parameter.empty else return_type
        raise InvalidTypeError(f"Command function must return {HookResult} object, got {return_type_name}")

    return Command(func=func, name=name, args=args)


def create_stub_command(name: str) -> Command:
    return Command(func=stub_command_callback, name=name, args=stub_command_args)


def stub_command_callback(_, __, *args) -> HookResult:
    text = L.likely_cmd_name_misspelling if args else L.stub_command_message
    bulletin.show_info(text)
    return HookResult(strategy=HookStrategy.CANCEL)


class InternalCmdUtils:
    register_command = cmd_utils_facade(register_command, "register_command", "Dispatcher.register_command()")
    warn_about_conflicts = cmd_utils_facade(warn_about_conflicts, "warn_about_conflicts", "Dispatcher.register_command()")
    _is_allowed_type = cmd_utils_facade(is_allowed_type, "_is_allowed_type", "commands.parsing.is_allowed_type()")
    _cast_arg = cmd_utils_facade(cast_arg, "_cast_arg", "commands.parsing.cast_arg()")
    _smart_cast = cmd_utils_facade(smart_cast, "_smart_cast", "commands.parsing.smart_cast()")
    parse_args = cmd_utils_facade(parse_args, "parse_args", "commands.parsing.parse_args()")
    create_command = cmd_utils_facade(create_command, "create_command", "Dispatcher.register_command()")
    create_stub_command = cmd_utils_facade(create_stub_command, "create_stub_command", "Dispatcher.register_stub_command()")
    stub_command_callback = cmd_utils_facade(stub_command_callback, "stub_command_callback", "Dispatcher.register_stub_command()")
    show_command_exception = cmd_utils_facade(show_command_exception, "show_command_exception", "commands.errors.show_command_exception()")


class Dispatcher:
    def __init__(self, plugin_id: str, prefix: str, commands_priority: int):
        self.plugin_id = plugin_id
        self.prefix = prefix
        self.commands_priority = commands_priority
        self.listeners: dict[str, Command] = {}  # command_name -> Command

    def set_priority(self, priority: int):
        self.commands_priority = priority
        command_manager.sort_dispatchers()
        cmd_logger.info(f"{self.plugin_id} dp: Set {priority} priority.")

    def set_prefix(self, prefix: str):
        if not self.validate_prefix(prefix):
            cmd_logger.error(f"{self.plugin_id} dp: Prefix validation failed (got '{prefix}').")
            return

        cmd_logger.info(f"{self.plugin_id} dp: Set '{prefix}' prefix.")
        self.prefix = prefix
        command_manager.update_dispatcher_prefix_cache(self.plugin_id)

    @staticmethod
    def validate_prefix(prefix: str) -> bool:
        return bool(prefix) and " " not in prefix

    def register_stub_command(self, name: str):
        command = create_stub_command(name=name)
        register_command(
            target=self.listeners,
            command=command,
            plugin_id=self.plugin_id,
        )
        return command

    def register_command(self, name: str, aliases: list[str] = None):
        def decorator(func: Callable[[], None]):
            command = create_command(func=func, name=name)
            if aliases:
                command.aliases = aliases
            register_command(
                target=self.listeners,
                command=command,
                plugin_id=self.plugin_id,
            )
            return command
        return decorator

    def unregister_command(self, name: str):
        cmd_logger.info(f"{self.plugin_id} dp: Unregistered command '{name}'.")
        self.listeners.pop(name, None)


class CommandManager:
    def __init__(self):
        self.dispatchers: dict[str, Dispatcher] = {}  # plugin_id -> Dispatcher
        self.prefixes_cache = JsonCacheFile("zwylib__cmds_prefixes", {}, owner=__id__)
        self.temporal = True

    def mark_as_not_temporal(self):
        self.temporal = False

    def remove_dispatcher(self, plugin_id: str | None):
        if plugin_id is None:
            plugin_id = get_plugin_id_from_stack(__id__)
        self.dispatchers.pop(plugin_id, None)
        cmd_logger.debug(f"Removed dispatcher for '{plugin_id}'.")

    def load_pending_commands(self):
        pending_commands: dict[str, list[Command]] = companion.module.pending_commands
        cmd_logger.debug("Loading pending commands:", pending_commands)

        for plugin_id, commands in pending_commands.items():
            if not commands:
                continue

            if not PluginRegistry.is_plugin_loaded_or_loading(plugin_id):
                cmd_logger.info(f"Pending commands of '{plugin_id}' weren't registered: plugin is missing or it's off.")
                continue

            dispatcher = self.get_dispatcher(plugin_id)
            for command in commands:
                dispatcher.listeners[command.name] = command

            cmd_logger.info(f"Registered all pending commands for '{plugin_id}'.")
        pending_commands.clear()

    def get_dispatcher(self, plugin_id: str | None = None, prefix: str = "default", commands_priority=-1) -> Dispatcher:
        if plugin_id is None:
            plugin_id = get_plugin_id_from_stack(__id__)

        if not prefix or prefix == "default":
            prefix = DEFAULT_COMMAND_PREFIX

        if plugin_id in self.prefixes_cache.content:
            prefix = self.prefixes_cache.content[plugin_id]

        if plugin_id not in self.dispatchers:
            self.dispatchers[plugin_id] = Dispatcher(
                plugin_id=plugin_id,
                prefix=prefix,
                commands_priority=commands_priority,
            )
            cmd_logger.debug(f"Dispatcher for '{plugin_id}' was created.")
            self.sort_dispatchers()

        cmd_logger.debug(f"Got dispatcher for '{plugin_id}' with prefix '{prefix}'.")
        return self.dispatchers[plugin_id]

    def sort_dispatchers(self):
        """Sorts dispatchers by their commands priority. Dispatchers with higher priority will be processed first."""
        self.dispatchers = dict(sorted(self.dispatchers.items(), key=lambda i: i[1].commands_priority, reverse=True))
        cmd_logger.debug("Dispatchers sorted by priority.")

    def save_commands_as_pending(self):
        cmd_logger.info("Saving all commands to pending list...")

        pending_commands: dict[str, list[Command]] = companion.module.pending_commands
        for plugin_id, dp in self.dispatchers.items():
            pending_commands[plugin_id] = list(dp.listeners.values())

    def unregister_all(self):
        cmd_logger.info("Unregistering all dispatchers...")
        self.dispatchers.clear()

    def update_dispatcher_prefix_cache(self, plugin_id: str):
        cmd_logger.info(f"Updating prefix cache for '{plugin_id}'...")
        dp = self.get_dispatcher(plugin_id)

        if dp.prefix == DEFAULT_COMMAND_PREFIX:
            cmd_logger.warning(f"'{plugin_id}' prefix is the same as the default. Removing from cache.")
            self.prefixes_cache.content.pop(plugin_id, None)
            self.prefixes_cache.write()
            return

        self.prefixes_cache.content[plugin_id] = dp.prefix
        self.prefixes_cache.write()

    def handle_send_message_hook(self, params, account: int) -> HookResult:
        original_text = getattr(params, "message")
        if not original_text:
            return HookResult()

        for plugin_id, dp in self.dispatchers.items():
            if not original_text.startswith(dp.prefix):
                continue

            msg_text = original_text[len(dp.prefix):].strip()
            try:
                args: list[Any] = shlex.split(msg_text)
            except ValueError:
                cmd_logger.debug("Message is not a command of", repr(plugin_id), "(unbalanced quotes).")
                continue

            if not args:
                continue

            cmd = dp.listeners.get(args[0])
            if not cmd:
                continue

            args = args[1:]
            while args and args[0] in cmd.subcommands:
                cmd = cmd.subcommands[args[0]]
                args = args[1:]

            cmd_logger.debug("Executing command", repr(cmd.name), "of", repr(plugin_id))
            args.insert(0, params)
            args.insert(1, account)

            try:
                parsed_args = parse_args(args, cmd.args)

                if inspect.iscoroutinefunction(cmd.func):
                    async_manager.submit(cmd.func(*parsed_args))
                    return HookResult(strategy=HookStrategy.CANCEL)
                else:
                    return cmd.func(*parsed_args)
            except Exception as e:
                if not cmd.error_handler:
                    show_command_exception(cmd, e)
                    return HookResult(strategy=HookStrategy.CANCEL)

                cmd_logger.debug(
                    f"An exception has been caught in '{cmd.name}' command execution.\n"
                    "Running error handler..."
                )

                try:
                    if inspect.iscoroutinefunction(cmd.error_handler):
                        async_manager.submit(cmd.error_handler(params, account, e))
                        return HookResult(strategy=HookStrategy.CANCEL)
                    else:
                        return cmd.error_handler(params, account, e)
                except Exception as e:
                    # really, bud?
                    show_command_exception(cmd, e, from_err_handler=True)
                    return HookResult(strategy=HookStrategy.CANCEL)
        return HookResult()


stub_command_signature = inspect.signature(stub_command_callback)
stub_command_args = [ArgSpec.from_parameter(param) for param in stub_command_signature.parameters.values()]

command_manager = CommandManager()
