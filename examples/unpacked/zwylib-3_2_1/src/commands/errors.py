from ..core.locales import L
from ..ui.bulletin import bulletin
from ..utils.logs import format_exc_from, cmd_logger


class CommandError(Exception):
    pass


class CannotCastError(CommandError):
    pass


class WrongArgumentAmountError(CommandError):
    pass


class MissingRequiredArgumentsError(CommandError):
    pass


class InvalidTypeError(CommandError):
    pass


def show_command_exception(cmd: "Command", exc: Exception, from_err_handler=False):
    message = f"Uncaught exception occurred while the execution of '{cmd.name}' command"
    if from_err_handler:
        message += "'s ERROR HANDLER"
    message += ":\n" + format_exc_from(exc)

    cmd_logger.error(message)
    bulletin.show_error_with_copy(
        L.command_execution_error(cmd_name=cmd.name),
        message
    )


MissingRequiredArguments = MissingRequiredArgumentsError
