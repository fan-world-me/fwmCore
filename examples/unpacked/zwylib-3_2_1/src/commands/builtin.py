import shlex
import inspect
from dataclasses import dataclass
from typing import Any, Optional

import markdown_utils
from base_plugin import HookResult, HookStrategy

from ..core.locales import L
from ..core.meta import __id__
from ..core import state
from ..utils.logs import format_exc_only, logger
from .errors import CannotCastError, WrongArgumentAmountError
from .manager import Command, command_manager
from .parsing import ArgSpec, parse_args


@dataclass
class CommandTestUnit:
    input: str
    arg_specs: tuple[inspect.Parameter, ...]
    expected_args: tuple[Any, ...] | None
    should_succeed: bool
    description: str
    expected_exception: type[Exception] | None = None


def register_zwylib_commands():
    logger.debug("Registering ZwyLib commands...")
    dp = command_manager.get_dispatcher(__id__)

    zwylib = dp.register_stub_command("zwylib")

    @zwylib.subcommand("cmds")
    def zwylib_cmds(params, _) -> HookResult:
        def collect_commands(command: Command, prefix=""):
            full_name = (prefix + " " + command.name).strip()
            names = [full_name]
            for sub in command.subcommands.values():
                names.extend(collect_commands(sub, prefix=full_name))
            return names

        lines = []
        # noinspection PyProtectedMember
        for dispatcher in command_manager.dispatchers.values():
            lines.append(f"\n- {dispatcher.plugin_id}:")
            for cmd in dispatcher.listeners.values():
                for name in collect_commands(cmd):
                    lines.append(f"\t- {name}")

        text = "\n".join(lines)
        parsed = markdown_utils.parse_markdown(text)

        params.message = parsed.text
        for ent in parsed.entities:
            params.entities.add(ent.to_tlrpc_object())

        return HookResult(strategy=HookStrategy.MODIFY_FINAL, params=params)

    @zwylib_cmds.subcommand("test")
    def test_command_system(params, _) -> HookResult:
        test_cases = COMMAND_TEST_CASES

        results = []
        for i, case in enumerate(test_cases):
            test_number = i + 1

            try:
                cmd_parameters = [ArgSpec.from_parameter(param) for param in case.arg_specs]
                args = shlex.split(case.input) if case.input.strip() else []
                parsed_args = parse_args(args, cmd_parameters)

                if case.should_succeed:
                    if parsed_args == case.expected_args:
                        results.append(f"Test {test_number} ({case.description}): Passed")
                    else:
                        results.append(f"Test {test_number} ({case.description}): Failed - Expected args {case.expected_args}, got {parsed_args}\nInput: {case.input}")
                else:
                    results.append(f"Test {test_number} ({case.description}): Failed - Expected to fail, but succeeded with args {parsed_args}\nInput: {case.input}")
            except Exception as e:
                if case.should_succeed:
                    results.append(f"Test {test_number} ({case.description}): Failed with {format_exc_only(e)}\nInput: {case.input}")
                elif case.expected_exception and isinstance(e, case.expected_exception):
                    results.append(f"Test {test_number} ({case.description}): Passed")
                else:
                    results.append(f"Test {test_number} ({case.description}): Failed with unexpected error {format_exc_only(e)}\nInput: {case.input}")

        text = "Command system tests:\n\n" + "\n\n".join(results)
        parsed = markdown_utils.parse_markdown(text)

        params.message = parsed.text
        for ent in parsed.entities:
            params.entities.add(ent.to_tlrpc_object())

        return HookResult(strategy=HookStrategy.MODIFY_FINAL, params=params)

    zwylib_au = zwylib.stub_subcommand("au")

    @zwylib_au.subcommand("list")
    def zwylib_au_list(params, _) -> HookResult:
        if state.autoupdater is None:
            text = L.au_not_initialised
        else:
            text = "ZwyLib autoupdater tasks:\n" + "\n".join([f"\t- [{i.plugin_id}](https://t.me/c/{i.channel_id}/{i.message_id})" for i in state.autoupdater.tasks])
        new_msg = markdown_utils.parse_markdown(text)

        params.message = new_msg.text
        for i in new_msg.entities:
            params.entities.add(i.to_tlrpc_object())

        return HookResult(strategy=HookStrategy.MODIFY_FINAL, params=params)


COMMAND_TEST_CASES = [
    CommandTestUnit(
        input="",
        arg_specs=(),
        expected_args=(),
        should_succeed=True,
        description="No arguments"
    ),
    CommandTestUnit(
        input="hi",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=inspect.Parameter.empty),
        ),
        expected_args=("hi",),
        should_succeed=True,
        description="Single mandatory not annotated argument"
    ),
    CommandTestUnit(
        input="hi",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Any),
        ),
        expected_args=("hi",),
        should_succeed=True,
        description="Single mandatory Any argument"
    ),
    CommandTestUnit(
        input="hi",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=str),
        ),
        expected_args=("hi",),
        should_succeed=True,
        description="Single mandatory str argument"
    ),
    CommandTestUnit(
        input="42.5",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=float),
        ),
        expected_args=(42.5,),
        should_succeed=True,
        description="Float argument"
    ),
    CommandTestUnit(
        input="true",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=bool),
        ),
        expected_args=(True,),
        should_succeed=True,
        description="Single mandatory bool argument"
    ),
    CommandTestUnit(
        input="",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int),
        ),
        expected_args=None,
        should_succeed=False,
        description="Missing mandatory int argument",
        expected_exception=WrongArgumentAmountError
    ),
    CommandTestUnit(
        input="",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=str, default="default"),
        ),
        expected_args=("default",),
        should_succeed=True,
        description="Argument with default value"
    ),
    CommandTestUnit(
        input="42 default 1",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int),
            inspect.Parameter(name="arg2", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=str),
            inspect.Parameter(name="arg3", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int),
        ),
        expected_args=(42, "default", 1),
        should_succeed=True,
        description="Multiple arguments with int and str"
    ),
    CommandTestUnit(
        input="hi",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Optional[str]),
        ),
        expected_args=("hi",),
        should_succeed=True,
        description="Optional str argument with valid input"
    ),
    CommandTestUnit(
        input="",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Optional[str]),
        ),
        expected_args=(None,),
        should_succeed=True,
        description="Optional str argument with no input"
    ),
    CommandTestUnit(
        input="hi",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Optional[int]),
        ),
        expected_args=(None,),
        should_succeed=False,
        description="Optional int argument with invalid input",
        expected_exception=CannotCastError
    ),
    CommandTestUnit(
        input="1 2 3",
        arg_specs=(
            inspect.Parameter(name="args", kind=inspect.Parameter.VAR_POSITIONAL, annotation=int),
        ),
        expected_args=(1, 2, 3),
        should_succeed=True,
        description="Variadic int arguments"
    ),
    CommandTestUnit(
        input="1 two 3",
        arg_specs=(
            inspect.Parameter(name="args", kind=inspect.Parameter.VAR_POSITIONAL, annotation=int),
        ),
        expected_args=(None, None, None),
        should_succeed=False,
        description="Variadic int arguments with invalid input",
        expected_exception=CannotCastError
    ),
    CommandTestUnit(
        input="",
        arg_specs=(
            inspect.Parameter(name="args", kind=inspect.Parameter.VAR_POSITIONAL, annotation=str),
        ),
        expected_args=(),
        should_succeed=True,
        description="Variadic str arguments with no input"
    ),
    CommandTestUnit(
        input="",
        arg_specs=(
            inspect.Parameter(name="args", kind=inspect.Parameter.VAR_POSITIONAL, annotation=inspect.Parameter.empty),
        ),
        expected_args=(),
        should_succeed=True,
        description="Variadic Any arguments with no input"
    ),
    CommandTestUnit(
        input="5",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int | None),
        ),
        expected_args=(5,),
        should_succeed=True,
        description="PEP 604 optional int argument with valid input"
    ),
    CommandTestUnit(
        input="",
        arg_specs=(
            inspect.Parameter(name="arg1", kind=inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int | None),
        ),
        expected_args=(None,),
        should_succeed=True,
        description="PEP 604 optional int argument with no input"
    ),
]
