"""Отчёты о крашах: свой перехватчик Java-крашей, а если лога нет, logcat через Shizuku."""
import os
import re
import time

from android_utils import run_on_ui_thread
from client_utils import get_last_fragment
from file_utils import get_files_dir
from java import dynamic_proxy, jclass
from org.telegram.messenger import AndroidUtilities, ApplicationLoader
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper

from . import backup, bg, i18n, shz
from .safe import report

_state = {"active": False, "handler": None, "previous": None}


def _path():
    folder = os.path.join(get_files_dir(), "fwmCore")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "crash.log")


def install():
    _state["active"] = True
    try:
        Thread = jclass("java.lang.Thread")
        if _state["handler"] is not None:
            return
        previous = Thread.getDefaultUncaughtExceptionHandler()
        path = _path()

        class Handler(dynamic_proxy(jclass("java.lang.Thread$UncaughtExceptionHandler"))):
            def uncaughtException(self, thread, error):
                try:
                    if _state["active"]:
                        text = str(jclass("android.util.Log").getStackTraceString(error))
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(f"{time.strftime('%F %T')} thread={thread.getName()}\n{error}\n{text}"[:20000])
                finally:
                    if previous is not None:
                        previous.uncaughtException(thread, error)

        handler = Handler()
        Thread.setDefaultUncaughtExceptionHandler(handler)
        _state.update(handler=handler, previous=previous)
    except Exception:
        report("crash install")


def uninstall():
    _state["active"] = False
    try:
        Thread = jclass("java.lang.Thread")
        handler = _state["handler"]
        # если после нас кто-то поставил свой обработчик, цепочку не трогаем
        if handler is not None and Thread.getDefaultUncaughtExceptionHandler() == handler:
            Thread.setDefaultUncaughtExceptionHandler(_state["previous"])
            _state["handler"] = None
    except Exception:
        report("crash uninstall")


def _from_logcat(package):
    code, out = shz.run("logcat -b crash -d -t 500", allow_unprivileged=False, quiet=True)
    if code != 0:
        return ""
    lines = out.splitlines()
    marks = [i for i, line in enumerate(lines)
             if f"Process: {package}" in line or f">>> {package} <<<" in line]
    if not marks:
        return ""
    start = max(0, marks[-1] - 8)
    return "\n".join(lines[start:start + 90])


def read():
    """-> (источник, текст)"""
    try:
        with open(_path(), encoding="utf-8") as f:
            text = f.read().strip()
        if text:
            return "fwmCore", text
    except OSError:
        pass
    package = str(ApplicationLoader.applicationContext.getPackageName())
    text = _from_logcat(package)
    if text:
        return "logcat (Shizuku)", text
    code, out = shz.run(f"dumpsys activity exit-info {package}", allow_unprivileged=False, quiet=True)
    if code == 0 and "reason=" in out:
        return "exit-info (Shizuku)", out[:6000]
    return "", ""


def suspects(text):
    found = []
    for pid in backup.installed():
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(pid)}(?![A-Za-z0-9_])", text, re.IGNORECASE):
            found.append(pid)
    return found


def _show(source, text, found):
    fragment = get_last_fragment()
    activity = fragment.getParentActivity() if fragment else None
    if activity is None:
        return
    tr = i18n.tr

    def copy(dialog, which):
        AndroidUtilities.addToClipboard(text)
        dialog.dismiss()

    def disable(dialog, which):
        ok = backup.set_plugin_enabled(found[0], False)
        dialog.dismiss()
        message = tr("Отключён: ", "Disabled: ") + found[0] if ok else tr("Не удалось отключить", "Could not disable")
        (BulletinHelper.show_info if ok else BulletinHelper.show_error)(message)

    def clear(dialog, which):
        try:
            os.remove(_path())
        except OSError:
            pass
        dialog.dismiss()

    head = tr("Источник: ", "Source: ") + source + "\n"
    head += (tr("Подозреваемые: ", "Suspects: ") + ", ".join(found) if found
             else tr("Плагин в стеке не найден.", "No plugin found in the trace."))
    builder = AlertDialogBuilder(activity)
    builder.set_title(tr("Последний краш", "Last crash"))
    builder.set_message(head + "\n\n" + text[:2500])
    builder.set_positive_button(tr("Копировать", "Copy"), copy)
    if found:
        builder.set_negative_button(tr("Отключить ", "Disable ") + found[0], disable)
    else:
        builder.set_negative_button(tr("Закрыть", "Close"), lambda d, w: d.dismiss())
    if source == "fwmCore":
        builder.set_neutral_button(tr("Очистить", "Clear"), clear)
    builder.show()


def _open():
    source, text = read()
    found = suspects(text) if text else []

    def ui():
        try:
            if text:
                _show(source, text, found)
            else:
                BulletinHelper.show_info(i18n.tr("Крашей не найдено (или нет доступа Shizuku)",
                                                 "No crashes found (or no Shizuku access)"))
        except Exception:
            report("crash dialog")

    run_on_ui_thread(ui)


def open_report(*_):
    bg.run("crash report", _open)
