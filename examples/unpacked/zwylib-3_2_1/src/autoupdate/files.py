import ast
import re
import json
import zipfile

from packaging.version import Version, InvalidVersion

from ..core.meta import parse_metainfo
from ..utils.logs import au_logger

ChangelogText = str | dict[str, str]
Changelog = str | dict[str, ChangelogText]


def read_plugin_file_meta(file_path: str) -> tuple[str | None, str | None]:
    try:
        if zipfile.is_zipfile(file_path):
            return read_elyx_meta(file_path)
        return read_legacy_meta(file_path)
    except Exception:
        au_logger.warning(f"Failed to read id and version from '{file_path}':", exc_info=True)
        return None, None


def read_plugin_changelog(file_path: str) -> Changelog | None:
    try:
        if zipfile.is_zipfile(file_path):
            return read_elyx_changelog(file_path)
        return read_legacy_changelog(file_path)
    except Exception:
        au_logger.warning(f"Failed to read the changelog from '{file_path}':", exc_info=True)
        return None


def read_plugin_requirements(file_path: str) -> dict[str, str]:
    try:
        if zipfile.is_zipfile(file_path):
            return read_elyx_requirements(file_path)
        with open(file_path, encoding="utf-8", errors="replace") as file:
            return read_source_requirements(file.read())
    except Exception:
        au_logger.warning(f"Failed to read the requirements from '{file_path}':", exc_info=True)
        return {}


def build_changelog(changelog: Changelog | None, old_version: str | None, new_version: str | None) -> ChangelogText:
    if not changelog:
        return ""
    if isinstance(changelog, str):
        return changelog.strip()

    old, new = parse_version(old_version), parse_version(new_version)
    entries = []
    for version, text in changelog.items():
        parsed = parse_version(version)
        if parsed is None or (old is not None and parsed <= old) or (new is not None and parsed > new):
            continue
        entries.append((parsed, version, text))
    entries.sort(key=lambda item: item[0], reverse=True)

    languages = list(dict.fromkeys(lang for _, _, text in entries if isinstance(text, dict) for lang in text))
    if not languages:
        return join_entries([(version, text) for _, version, text in entries])
    return {lang: join_entries([(version, pick_language(text, lang)) for _, version, text in entries]) for lang in languages}


def join_entries(entries: list[tuple[str, str]]) -> str:
    entries = [(version, text.strip()) for version, text in entries]
    if len(entries) == 1:
        return entries[0][1]
    return "\n\n".join(f"**{version}**\n{text}" for version, text in entries)


def pick_language(text: ChangelogText, lang: str | None) -> str:
    if isinstance(text, str):
        return text
    for key in (lang, DEFAULT_LANGUAGE):
        if key in text:
            return text[key]
    return next(iter(text.values()), "")


def clip_changelog(text: ChangelogText, limit: int) -> ChangelogText:
    if isinstance(text, str):
        return text[:limit]
    return {lang: value[:limit] for lang, value in text.items()}


def read_elyx_changelog(file_path: str) -> Changelog | None:
    with zipfile.ZipFile(file_path) as archive:
        if CHANGELOG_FILE not in archive.namelist():
            return None
        return normalize_changelog(json.loads(archive.read(CHANGELOG_FILE).decode("utf-8")))


def read_legacy_changelog(file_path: str) -> Changelog | None:
    with open(file_path, encoding="utf-8", errors="replace") as file:
        tree = ast.parse(file.read())

    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == CHANGELOG_VARIABLE:
            return normalize_changelog(ast.literal_eval(node.value))
    return None


def normalize_changelog(value) -> Changelog | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return {str(version): normalized for version, text in value.items() if (normalized := normalize_text(text))} or None
    return None


def normalize_text(value) -> ChangelogText | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return {str(lang): text for lang, text in value.items() if isinstance(text, str)} or None
    return None


def parse_version(version: str | None) -> Version | None:
    try:
        return Version(version) if version else None
    except InvalidVersion:
        return None


def read_elyx_meta(file_path: str) -> tuple[str | None, str | None]:
    with zipfile.ZipFile(file_path) as archive:
        names = archive.namelist()
        for name in ("metainfo.yml", "metainfo.yaml"):
            if name in names:
                metainfo = parse_metainfo(archive.read(name).decode("utf-8", errors="replace"))
                return metainfo.get("id"), metainfo.get("version")
    return None, None


def read_legacy_meta(file_path: str) -> tuple[str | None, str | None]:
    with open(file_path, encoding="utf-8", errors="replace") as file:
        tree = ast.parse(file.read())

    values = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and target.id in ("__id__", "__version__") \
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            values[target.id] = node.value.value
    return values.get("__id__"), values.get("__version__")


def read_elyx_requirements(file_path: str) -> dict[str, str]:
    requirements = {}
    with zipfile.ZipFile(file_path) as archive:
        names = archive.namelist()
        metainfo_text = next((archive.read(name).decode("utf-8", errors="replace")
                              for name in ("metainfo.yml", "metainfo.yaml") if name in names), "")
        refmap_text = next((archive.read(name).decode("utf-8", errors="replace")
                            for name in ("refmap.yml", "refmap.yaml") if name in names), "")
        main = parse_metainfo(refmap_text).get("main")
        if main and main in names:
            requirements.update(read_source_requirements(archive.read(main).decode("utf-8", errors="replace")))

    metainfo = parse_metainfo(metainfo_text)
    if app_version := metainfo.get("app_version") or metainfo.get("min_version"):
        requirements[REQUIREMENT_APP] = app_version
    if match := ELYX_REQUIRES_LIB_RE.search(metainfo_text):
        requirements.setdefault(REQUIREMENT_LIB, match.group(1))
    return requirements


def read_source_requirements(source: str) -> dict[str, str]:
    requirements = {}
    for node in ast.parse(source).body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        if not isinstance(node.value, ast.Constant) or not isinstance(node.value.value, str):
            continue
        key = SOURCE_REQUIREMENTS.get(node.targets[0].id)
        if key is not None:
            requirements[key] = node.value.value
    return requirements


CHANGELOG_FILE = "changelog.json"
CHANGELOG_VARIABLE = "__changelog__"
DEFAULT_LANGUAGE = "en"
REQUIREMENT_APP = "app"
REQUIREMENT_LIB = "lib"
SOURCE_REQUIREMENTS = {"__min_version__": REQUIREMENT_APP, "REQUIRED_ZWYLIB_VERSION": REQUIREMENT_LIB}
ELYX_REQUIRES_LIB_RE = re.compile(r"^\s+zwylib\s*\(([^)\s]+)\)", re.MULTILINE)