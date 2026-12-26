import re
import sys
import threading
import types
from collections import deque

import plugin_settings
from android_utils import run_on_ui_thread
from client_utils import get_last_fragment
from ui.alert import AlertDialogBuilder

from . import i18n, shz
from .safe import guard, report

NAME = "fwmcore_shizuku"
ALIAS = "fwmCore_shizuku"
VERSION = "1.0"
PREFIX = "shzgrant_"
PID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{1,63}$")

_plugin = None
_queue = deque()
_showing = False
_closed = True


def _valid(pid):
    return isinstance(pid, str) and bool(PID_RE.match(pid))


def grants():
    if _plugin is None:
        return []
    values = {}
    try:
        values = dict(plugin_settings.get_all_settings(shz.SELF) or {})
    except Exception:
        report("shz grants")
    result = []
    for key, value in values.items():
        name = str(key)
        if name.startswith(PREFIX) and value is True:
            pid = name[len(PREFIX):]
            if _valid(pid):
                result.append(pid)
    return sorted(result)


def is_allowed(pid):
    if not _valid(pid) or _plugin is None:
        return False
    try:
        return _plugin.get_setting(PREFIX + pid, False) is True
    except Exception:
        report("shz is_allowed")
        return False


def _finish(done, *args):
    if not callable(done):
        return
    try:
        done(*args)
    except Exception:
        report("shz callback")


def _next_dialog():
    global _showing
    if _showing or _closed or not _queue:
        return
    pid, done = _queue.popleft()
    if is_allowed(pid):
        _finish(done, True)
        _next_dialog()
        return
    _showing = True

    def show():
        if _closed:
            _showing = False
            _finish(done, False)
            return
        answered = [False]

        def answer(ok):
            global _showing
            if answered[0]:
                return
            answered[0] = True
            _showing = False
            if ok and _plugin is not None and _valid(pid):
                try:
                    _plugin.set_setting(PREFIX + pid, True)
                except Exception:
                    report("shz grant")
                    ok = False
            _finish(done, ok)
            _next_dialog()

        try:
            fragment = get_last_fragment()
            activity = fragment.getParentActivity() if fragment else None
            if activity is None:
                answer(False)
                return
            builder = AlertDialogBuilder(activity)
            builder.set_title("Shizuku API")
            builder.set_message(i18n.tr(
                "Плагин «%s» сможет выполнять любые shell-команды через Shizuku.",
                "Plugin '%s' will be able to run any shell command via Shizuku.") % pid)
            builder.set_positive_button(i18n.tr("Разрешить", "Allow"), lambda d, w: (answer(True), d.dismiss()))
            builder.set_negative_button(i18n.tr("Отказать", "Deny"), lambda d, w: (answer(False), d.dismiss()))
            builder.set_on_dismiss_listener(lambda d: answer(False))
            builder.create()
            builder.set_cancelable(False)
            builder.show()
        except Exception:
            report("shz dialog")
            answer(False)

    run_on_ui_thread(show)


def request(pid, done=None):
    if _closed or not _valid(pid):
        _finish(done, False)
        return
    if is_allowed(pid):
        _finish(done, True)
        return
    if len(_queue) >= 20:
        _finish(done, False)
        return
    _queue.append((pid, done))
    _next_dialog()


def run(pid, cmd, done=None):
    if not is_allowed(pid):
        _finish(done, (-1, "нет доступа"))
        return
    command = shz.clean_cmd(cmd)
    if not command:
        _finish(done, (-1, "пустая команда"))
        return
    try:
        timeout = int(_plugin.get_setting("shz_timeout", shz.TIMEOUT)) if _plugin else shz.TIMEOUT
    except Exception:
        timeout = shz.TIMEOUT
    timeout = max(1, min(timeout, 120))
    threading.Thread(target=lambda: _finish(done, shz.run(command, pid=pid, timeout=timeout, allow_unprivileged=False)), daemon=True).start()


def revoke(pid, refresh=True):
    if _plugin is None or not _valid(pid):
        return False
    try:
        _plugin.set_setting(PREFIX + pid, False)
        if refresh:
            run_on_ui_thread(_plugin.refresh_settings)
        return True
    except Exception:
        report("shz revoke")
        return False


def revoke_all(refresh=True):
    for pid in grants():
        revoke(pid, refresh=False)
    if refresh and _plugin is not None:
        run_on_ui_thread(_plugin.refresh_settings)


@guard("shz install")
def install(plugin):
    global _plugin, _closed
    uninstall()
    _plugin = plugin
    _closed = False
    api = types.ModuleType(NAME)
    api.NAME = NAME
    api.VERSION = VERSION
    api.request = request
    api.run = run
    api.is_allowed = is_allowed
    api.status = shz.status
    api.grants = grants
    sys.modules[NAME] = api
    sys.modules[ALIAS] = api
    return api


@guard("shz uninstall")
def uninstall():
    global _plugin, _closed, _showing
    _closed = True
    pending = list(_queue)
    _queue.clear()
    _showing = False
    sys.modules.pop(NAME, None)
    sys.modules.pop(ALIAS, None)
    _plugin = None
    for _, done in pending:
        _finish(done, False)
