"""Совместимость с другими плагинами: Quanta!, Malware Blocker, ZwyLib."""
import base64
import hashlib
import json
import os

from android_utils import run_on_ui_thread
from client_utils import get_last_fragment
from org.telegram.messenger import AndroidUtilities
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper
from ui.settings import Divider, Header, Text

from . import backup, bg, i18n, quanta
from .safe import report

MB_ID = "malware_blocker"
ZWY_ID = "zwylib"
MB_MIN_VERSION = 126


def find_id(pid):
    return next((x for x in backup.installed() if x.lower() == pid), None)


def notify(text, ok=True):
    fn = BulletinHelper.show_info if ok else BulletinHelper.show_error
    run_on_ui_thread(lambda: fn(text))


def read_base(raw):
    """База Malware Blocker -> (версия, множество sha256) или None. Подпись не проверяется."""
    try:
        data = json.loads(base64.b64decode(json.loads(raw)["payload"]))
        if data.get("kind") != "pbl-db" or data.get("version", 0) < MB_MIN_VERSION:
            return None
        return data["version"], {str(x["h"]).lower() for x in data["entries"]["sha256"]}
    except Exception:
        report("compat base")
        return None


def _storage(name):
    from org.telegram.messenger import ApplicationLoader
    return os.path.join(str(ApplicationLoader.getFilesDirFixed().getAbsolutePath()), MB_ID, name)


def load_base():
    """Свежайшая из скачанной и вшитой в плагин базы. Берётся из установленного Malware Blocker."""
    found = []
    try:
        with open(_storage("pbl-db.json"), "rb") as f:
            found.append(read_base(f.read()))
    except Exception:
        pass
    for name, raw in backup.sources(find_id(MB_ID) or MB_ID).items():
        if name.endswith("res/mb_base.json"):
            found.append(read_base(raw))
    return max((x for x in found if x), key=lambda x: x[0], default=None)


def check_plugin(pid):
    """-> ("bad" | "clean" | "unknown" | "no_base", версия базы)"""
    base = load_base()
    if base is None:
        return "no_base", 0
    version, known = base
    path = backup.plugin_path(pid)
    if not path or not os.path.isfile(path):
        return "unknown", version
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    return ("bad" if digest in known else "clean"), version


def _run_check(pid):
    result, version = check_plugin(pid)
    text = {
        "bad": i18n.tr("найден в базе вредоносных!", "found in the malware base!"),
        "clean": i18n.tr("в базе вредоносных не найден", "not found in the malware base"),
        "unknown": i18n.tr("нечего проверять: нет исходного файла", "no original file to check"),
        "no_base": i18n.tr("нет базы Malware Blocker", "no Malware Blocker base"),
    }[result]
    if version:
        text += f" (v{version})"
    notify(f"{pid}: {text}", result == "clean")


def malware_page():
    if not find_id(MB_ID):
        return [Text(text=i18n.tr("Malware Blocker не установлен", "Malware Blocker is not installed"), icon="msg_info")]
    return [
        Header(text=i18n.tr("Выбери плагин для проверки", "Pick a plugin to check")),
        Divider(text=i18n.tr("«Не найден в базе» не значит, что плагин безопасен.",
                             "\"Not found\" does not mean the plugin is safe.")),
        *[Text(text=pid, icon="msg_policy", on_click=lambda *_, p=pid: bg.run("compat check", _run_check, p))
          for pid in backup.installed() if pid.lower() != MB_ID],
    ]


def quanta_click(*_):
    info = quanta.status()
    if info["present"] and info["master"] and info["ok"]:
        notify(i18n.tr("Quanta!: разрешения выданы", "Quanta!: permissions granted"))
    else:
        notify(quanta.guide(), False)


def zwylib_click(*_):
    notify(i18n.tr("ZwyLib: интеграция пока не сделана", "ZwyLib: integration is not implemented yet"))


def rows():
    def state(pid):
        return i18n.tr("установлен", "installed") if find_id(pid) else i18n.tr("не установлен", "not installed")

    return [
        Header(text=i18n.tr("Совместимость", "Compatibility")),
        Text(text=f"Quanta! · {state('quanta')}", icon="msg_permissions", on_click=quanta_click),
        Text(text=f"Malware Blocker · {state(MB_ID)}", icon="msg_policy", create_sub_fragment=malware_page),
        Text(text=f"ZwyLib · {state(ZWY_ID)}", icon="msg_addbot", on_click=zwylib_click),
    ]


def _show_doc(title, text, code):
    fragment = get_last_fragment()
    activity = fragment.getParentActivity() if fragment else None
    if activity is None:
        return

    def copy(dialog, which):
        AndroidUtilities.addToClipboard(code)
        dialog.dismiss()
        notify(i18n.tr("Код скопирован", "Code copied"))

    try:
        builder = AlertDialogBuilder(activity)
        builder.set_title(title)
        builder.set_message(text + "\n\n" + code)
        builder.set_positive_button(i18n.tr("Копировать", "Copy"), copy)
        builder.set_negative_button(i18n.tr("Закрыть", "Close"), lambda d, w: d.dismiss())
        builder.show()
    except Exception:
        report("api doc")


def api_doc():
    tr = i18n.tr

    def item(name, icon, title, text, code):
        return Text(text=name, icon=icon,
                    on_click=lambda *_: run_on_ui_thread(lambda: _show_doc(title, text, code)))

    example = """import fwmcore_shizuku as fwm

PID = "my_plugin"

def result(res):
    code, output = res
    print(code, output)

def granted(ok):
    if ok:
        fwm.run(PID, "id", result)

fwm.request(PID, granted)"""

    return [
        Header(text="fwmcore_shizuku 1.0"),
        item(tr("Быстрый старт", "Quick start"), "msg_info", tr("Быстрый старт", "Quick start"),
             tr("Полный пример: спросить доступ и выполнить команду. fwmCore должен быть включён.",
                "Full example: ask for access and run a command. fwmCore must be enabled."), example),
        Divider(text=tr("Нажми на пункт, чтобы увидеть описание и скопировать код.",
                        "Tap an item to see details and copy the code.")),
        Header(text=tr("Функции", "Functions")),
        item("request()", "msg_permissions", "request(pid, done)",
             tr("Показывает пользователю запрос доступа. done получает True или False.",
                "Asks the user for access. done receives True or False."),
             'fwm.request("my_plugin", lambda ok: print(ok))'),
        item("run()", "msg_policy", "run(pid, cmd, done)",
             tr("Выполняет команду. done получает (код, вывод). Без доступа код -1. "
                "done может прийти не в UI-потоке.",
                "Runs a command. done receives (code, output). Code is -1 without access. "
                "done may arrive off the UI thread."),
             'fwm.run("my_plugin", "id", lambda res: print(res))'),
        item("is_allowed()", "msg_list", "is_allowed(pid)",
             tr("True, если пользователь уже дал доступ.", "True if access is already granted."),
             'fwm.is_allowed("my_plugin")'),
        item("status()", "msg_list", "status()",
             tr("Что сейчас доступно: Shizuku, root.", "Available backends: Shizuku, root."),
             "print(fwm.status())"),
        item("grants()", "msg_list", "grants()",
             tr("Список плагинов, которым выдан доступ.", "Plugins that have access."),
             "print(fwm.grants())"),
    ]
