import re

from base_plugin import HookResult, HookStrategy

from java.util import ArrayList
from org.telegram.tgnet import TLRPC

from .logs import logger


class TraceCollapser:
    PREFILTER = re.compile(r"Traceback \(most recent call last\):|^[ \t]*at[ \t]+[\w$.<>-]+\(", re.MULTILINE)
    PY_START = re.compile(r"^\s*Traceback \(most recent call last\):\s*$")
    PY_FRAME = re.compile(r'^\s+File ".*", line \d+')
    JAVA_FRAME = re.compile(r"^\s*at\s+[\w$.<>-]+\([^()]*\)\s*$")
    JAVA_HEADER = re.compile(r"^\s*(?:Caused by:\s*)?[\w$.]+(?:Exception|Error|Throwable)\b.*$")
    JAVA_MORE = re.compile(r"^\s*\.\.\.\s+\d+\s+more\s*$")

    @classmethod
    def handle_send_message_hook(cls, params, _: int) -> HookResult:
        try:
            text = params.message
            spans = cls.find_traceback_spans(text)
            if not spans:
                return HookResult()

            entities = params.entities if params.entities is not None else ArrayList()
            quoted = [
                (entity.offset, entity.offset + entity.length)
                for entity in entities.toArray()
                if isinstance(entity, TLRPC.TL_messageEntityBlockquote)
            ]

            added = 0
            for start, end in spans:
                offset = utf16_len(text[:start])
                length = utf16_len(text[start:end])
                if any(offset < quote_end and quote_start < offset + length for quote_start, quote_end in quoted):
                    continue

                entity = TLRPC.TL_messageEntityBlockquote()
                entity.collapsed = True
                entity.offset = offset
                entity.length = length
                entities.add(entity)
                added += 1

            if not added:
                return HookResult()

            params.entities = entities
            return HookResult(strategy=HookStrategy.MODIFY, params=params)
        except Exception:
            logger.error("Error in traceback wrapper hook:", exc_info=True)
            return HookResult()

    @classmethod
    def find_traceback_spans(cls, text: str) -> list[tuple[int, int]]:
        if not text or not cls.PREFILTER.search(text):
            return []

        lines = text.split("\n")
        line_starts = []
        position = 0
        for line in lines:
            line_starts.append(position)
            position += len(line) + 1

        spans = []
        index = 0
        while index < len(lines):
            end = index
            if cls.PY_START.match(lines[index]):
                end = cls.python_block_end(lines, index)
            elif cls.is_java_line(lines[index]):
                end = cls.java_block_end(lines, index)

            if end > index:
                spans.append((line_starts[index], line_starts[end - 1] + len(lines[end - 1].rstrip())))
                index = end
            else:
                index += 1
        return spans

    @classmethod
    def python_block_end(cls, lines: list[str], start: int) -> int:
        end = start + 1
        while end < len(lines) and lines[end][:1].isspace() and lines[end].strip():
            end += 1
        if end < len(lines) and lines[end].strip():
            end += 1

        if not any(cls.PY_FRAME.match(line) for line in lines[start + 1:end]):
            return start
        return end

    @classmethod
    def is_java_line(cls, line: str) -> bool:
        return bool(cls.JAVA_FRAME.match(line) or cls.JAVA_HEADER.match(line) or cls.JAVA_MORE.match(line))

    @classmethod
    def java_block_end(cls, lines: list[str], start: int) -> int:
        end = start
        while end < len(lines) and cls.is_java_line(lines[end]):
            end += 1

        if not any(cls.JAVA_FRAME.match(line) for line in lines[start:end]):
            return start
        return end


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2
