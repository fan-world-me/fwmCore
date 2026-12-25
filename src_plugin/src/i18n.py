import os

import plugin_settings

from .safe import report

SELF = "fwmCore"
CATALOGS = {"ru": {}, "en": {}}
LOADED = False


def _simple_yaml(text):
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().strip('"\'')
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        result[key] = value.replace("\\n", "\n")
    return result


def _load():
    global LOADED
    if LOADED:
        return
    LOADED = True
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        try:
            import yaml
            parse = yaml.safe_load
        except ImportError:
            parse = _simple_yaml
        for code in ("ru", "en"):
            path = os.path.join(root, "strings", f"strings_{code}.yml")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    CATALOGS[code] = parse(f.read()) or {}
    except Exception:
        report("i18n load")


def choice():
    try:
        values = dict(plugin_settings.get_all_settings(SELF) or {})
        return str(values.get("lang", "auto") or "auto")
    except Exception:
        return "auto"


def lang():
    selected = choice()
    if selected in ("ru", "en"):
        return selected
    try:
        from org.telegram.messenger import LocaleController
        code = str(LocaleController.getInstance().getCurrentLocale().getLanguage())
    except Exception:
        code = "en"
    return "ru" if code in ("ru", "uk", "be") else "en"


def tr(ru, en):
    _load()
    code = lang()
    return CATALOGS[code].get(ru) or (ru if code == "ru" else en)


def set_choice(value):
    if value not in ("auto", "ru", "en"):
        return
    try:
        plugin_settings.set_setting(SELF, "lang", value)
    except Exception:
        report("i18n set")


def toggle():
    code = lang()
    nxt = "en" if code == "ru" else "ru"
    set_choice(nxt)
    return nxt
