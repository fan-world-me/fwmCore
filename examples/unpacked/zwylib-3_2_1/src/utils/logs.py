import logging
import traceback
from collections.abc import Mapping
from typing import Any

from android_utils import log as internal_log

from java.lang import Object as JObject
from com.exteragram.messenger.utils import AppUtils

from ..core.meta import __id__


MAX_ARG_LENGTH = 4000


def is_java_obj(obj):
    return isinstance(obj, JObject)


def truncate(text: str) -> str:
    if len(text) <= MAX_ARG_LENGTH:
        return text
    return f"{text[:MAX_ARG_LENGTH]}... (+{len(text) - MAX_ARG_LENGTH} chars)"


def safe_mapper(obj: Any):
    try:
        if is_java_obj(obj):
            return truncate(AppUtils.getGson().toJson(obj))
        return truncate(str(obj))
    except Exception:
        try:
            if is_java_obj(obj):
                cls_name = obj.getClass().getSimpleName()
                obj_hash = hex(id(obj))[-8:]
                return f"<{cls_name}@{obj_hash}>"
            return str(obj)
        except Exception:
            return f"<UNREPRESENTABLE_{type(obj).__name__}>"


def format_exc_info(exc_info) -> str:
    if isinstance(exc_info, BaseException):
        lines = traceback.format_exception(type(exc_info), exc_info, exc_info.__traceback__)
    elif isinstance(exc_info, tuple):
        lines = traceback.format_exception(*exc_info)
    else:
        lines = [traceback.format_exc()]
    return "".join(lines).strip()


class LogcatHandler(logging.Handler):
    def emit(self, record: logging.LogRecord):
        try:
            args = record.args
            if isinstance(args, Mapping):
                args = (args,)

            text = f"{safe_mapper(record.msg)} {' '.join(map(safe_mapper, args or ()))}".strip()
            output = f"[{record.levelname}] [{record.name}] [{record.funcName}] {text}"
            if record.exc_info and record.exc_info[0] is not None:
                output += f"\n{format_exc_info(record.exc_info)}"
            if record.stack_info:
                output += f"\n{record.stack_info}"

            internal_log(output)
        except Exception:
            self.handleError(record)


CustomLogger = logging.Logger


def build_log(plugin_name: str, level=logging.NOTSET) -> logging.Logger:
    new_logger = logging.getLogger(plugin_name)
    new_logger.handlers.clear()
    new_logger.addHandler(handler)
    new_logger.propagate = False
    new_logger.setLevel(level)
    return new_logger


def format_exc() -> str:
    return traceback.format_exc().strip()


def format_exc_from(e: Exception) -> str:
    exc_info = traceback.format_exception(type(e), e, e.__traceback__)
    return "".join(exc_info).strip()


def format_exc_only(e: Exception) -> str:
    exc_info = traceback.format_exception_only(type(e), e)
    return "".join(exc_info).strip()


if logging.getLoggerClass().__name__ in ("CustomLogger", "_CustomLogger"):
    logging.setLoggerClass(logging.Logger)

handler = LogcatHandler()
logger = build_log(__id__)
cmd_logger = build_log(f"{__id__}.commands")
au_logger = build_log(f"{__id__}.autoupdater")
req_logger = build_log(f"{__id__}.requests")
async_logger = build_log(f"{__id__}.async")
hu_logger = build_log(f"{__id__}.hookutils")
