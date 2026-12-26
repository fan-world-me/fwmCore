import re
import os.path
import traceback
from typing import TypeVar

import file_utils

from org.telegram.messenger import ApplicationLoader


def read_metainfo() -> dict[str, str]:
    with open(os.path.join(PACKAGE_DIR, "metainfo.yml"), encoding="utf-8") as file:
        return parse_metainfo(file.read())


def parse_metainfo(text: str) -> dict[str, str]:
    metainfo = {}
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z_]+):\s*(.*?)\s*$", line)
        if not match:
            continue

        value = match.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        metainfo[match.group(1)] = value
    return metainfo


def resolve_string(value: str) -> str:
    match = re.fullmatch(r"\{(\w+)\}", value)
    if not match:
        return value
    try:
        with open(os.path.join(PACKAGE_DIR, "strings", "strings_en.yml"), encoding="utf-8") as file:
            return parse_metainfo(file.read()).get(match.group(1), value)
    except OSError:
        return value


def get_plugin_id_from_stack(fallback: str | None = None) -> str | None:
    stack = traceback.StackSummary.extract(traceback.walk_stack(None), lookup_lines=False)
    for frame_summary in stack:
        plugin_id = plugin_id_from_path(frame_summary.filename)
        if plugin_id is not None and plugin_id != __id__:
            return plugin_id
    return fallback


def plugin_id_from_path(file_path: str) -> str | None:
    index = file_path.find(plugins_dir)
    if index < 0:
        return None

    parts = file_path[index + len(plugins_dir):].replace("\\", "/").strip("/").split("/")
    if parts[0] == "ElyxPlugins":
        return parts[1] if len(parts) > 2 else None
    return os.path.splitext(parts[-1])[0]


PACKAGE_DIR = os.path.join(file_utils.get_plugins_dir(), "ElyxPlugins", "zwylib")
METAINFO = read_metainfo()

LIB_NAME = METAINFO["name"]
__description__ = resolve_string(METAINFO["description"])
__icon__ = METAINFO["icon"]
__id__ = METAINFO["id"]
__version__ = METAINFO["version"]
__author__ = METAINFO["author"]
__min_version__ = METAINFO["app_version"].lstrip(">=")

T = TypeVar("T")
ASYNC_SHARED_KEY = "_zwylib_async_shared"

plugins_dir = file_utils.get_plugins_dir()
CACHE_DIRECTORY = os.path.join(plugins_dir, "cache")
DATA_DIRECTORY = os.path.join(str(ApplicationLoader.applicationContext.getFilesDir().getAbsolutePath()), "zwylib", "cache")
AUTHOR_PUBKEYS = [
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE/0GAK8CMfrc2xCmDu2fo1KAPyypZWOERvNYpAWV6RUBEpYnrnI4uCcxzsBwN8PAdyawm3afeG3i0aoGrV2Eflw==",
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE61WL6kNrESX7znQnfadnT7poTr2J3DXZOlXoXs7oF3l4URLcdhgG2tmTlzlEsUJQsjQ04YQvbe1BsBb8kGRowg==",
]
