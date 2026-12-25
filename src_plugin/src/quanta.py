import plugin_settings

from .integrity import SELF

REQUIRED = ("ui", "hooks", "files", "network", "messages.send", "messages.read", "intents", "native")
LEVELS = {0: "ISOLATED", 1: "GATED", 2: "TRUSTED"}


def present():
    try:
        from com.exteragram.messenger.plugins import PluginsController
        return PluginsController.getInstance().plugins.containsKey("quanta")
    except Exception:
        return False


def status():
    result = {"present": present(), "master": False, "level": None, "missing": [], "ok": True}
    try:
        values = dict(plugin_settings.get_all_settings("quanta") or {})
    except Exception:
        return result
    result["master"] = bool(values.get("plugin_permissions_enabled", False))
    if not result["present"] or not result["master"]:
        return result
    level = values.get("perm_level_" + SELF)
    try:
        result["level"] = int(level) if level is not None else None
    except Exception:
        result["level"] = None
    result["missing"] = [perm for perm in REQUIRED
                         if not bool(values.get(f"perm_{SELF}_{perm}", False))]
    result["ok"] = (result["level"] == 2 and not result["missing"])
    return result


def guide():
    info = status()
    if not info["present"]:
        return "Quanta! не установлен"
    if not info["master"]:
        return "Quanta! установлен, но Permission Gate выключен"
    level = LEVELS.get(info["level"], "не задан")
    missing = ", ".join(info["missing"]) or "нет"
    return (f"Quanta! Permission Gate: уровень {level}, не выданы: {missing}\n"
            "Quanta! → Разрешения плагинов → fwmCore → Доверенный (TRUSTED) и все разрешения.\n"
            "Без этого Quanta! снимает хуки и отключает плагин.")
