import contextlib
import io
import json
import os
import re
import sys
import threading
import time
import traceback
from collections import deque

from . import i18n, shz

EVENTS = deque(maxlen=500)
HOOKS = {}
_STARTS = {}
_LOCK = threading.Lock()
_SEQ = 0
_EVENT_SEQ = 0
_PLUGIN = None

try:
    from base_plugin import MethodHook as _MethodHook
except ImportError:
    _MethodHook = object

try:
    from hook_utils import find_class as _find_class
except ImportError:
    _find_class = None

try:
    from java import jclass as _jclass
except ImportError:
    _jclass = None


class TraceHook(_MethodHook):
    def __init__(self, entry):
        self.entry = entry

    def before_hooked_method(self, param):
        if param is None:
            return
        entry = self.entry
        entry["hits"] += 1
        _STARTS[threading.get_ident()] = time.perf_counter()
        try:
            args = param.args
            entry["args"] = [_brief(x) for x in list(args)][:8] if args else []
        except Exception:
            entry["args"] = []

    def after_hooked_method(self, param):
        try:
            started = _STARTS.pop(threading.get_ident(), None)
            ms = round((time.perf_counter() - started) * 1000, 2) if started else 0.0
            entry = self.entry
            entry["last_ms"] = ms
            entry["total_ms"] = round(entry["total_ms"] + ms, 2)
            result = _brief(param.getResult()) if param is not None else None
            _record(entry, result, ms)
        except Exception:
            pass


def _record(entry, result, ms):
    global _EVENT_SEQ
    with _LOCK:
        _EVENT_SEQ += 1
        EVENTS.append({
            "seq": _EVENT_SEQ,
            "id": entry["id"],
            "method": entry["name"],
            "args": entry.get("args", []),
            "result": result,
            "ms": ms,
            "time": time.strftime("%T"),
        })


def _brief(value):
    try:
        text = str(value)
    except Exception:
        return "<unprintable>"
    return text[:160]


def attach(plugin):
    global _PLUGIN
    _PLUGIN = plugin
    namespace = globals().get("_NS")
    if namespace is not None:
        namespace["plugin"] = plugin


def _namespace():
    ns = {
        "__name__": "__fwmcore_console__",
        "__builtins__": __builtins__,
        "os": os,
        "sys": sys,
        "json": json,
        "re": re,
        "time": time,
        "threading": threading,
        "traceback": traceback,
        "jclass": _jclass,
        "find_class": _find_class,
        "MethodHook": _MethodHook,
        "plugin": _PLUGIN,
        "shz": shz,
        "console": sys.modules[__name__],
    }
    try:
        from android_utils import run_on_ui_thread
        from client_utils import get_last_fragment
        from org.telegram.messenger import AndroidUtilities, UserConfig
        ns["run_on_ui_thread"] = run_on_ui_thread
        ns["get_last_fragment"] = get_last_fragment
        ns["AndroidUtilities"] = AndroidUtilities
        ns["UserConfig"] = UserConfig
    except Exception:
        pass
    return ns


def help_text(topic=""):
    t = i18n.tr
    docs = {
        "sh": (t("команда оболочки", "shell command"),
               t("sh <команда>  или  $<команда>\n"
                 "Идёт через Shizuku, иначе root, иначе обычный sh.\n"
                 "В конце вывода: [способ · exit код].\n"
                 "ls, pm, am, getprop, dumpsys, logcat и т.п. можно без sh.",
                 "sh <command>  or  $<command>\n"
                 "Runs via Shizuku, else root, else plain sh.\n"
                 "Output ends with [backend · exit code].\n"
                 "ls, pm, am, getprop, dumpsys, logcat etc. work without sh."),
               ("sh id", "pm list packages -3", "getprop ro.product.model", "$df -h")),
        "python": (t("код внутри приложения", "code inside the app"),
                   t("Всё, что не команда, выполняется как Python.\n"
                     "Значение выражения выводится, переменные живут до reset.\n"
                     "Доступно: plugin, shz, jclass, find_class, MethodHook,\n"
                     "UserConfig, AndroidUtilities, get_last_fragment,\n"
                     "run_on_ui_thread, os, sys, json, re, time.",
                     "Anything that is not a command runs as Python.\n"
                     "Expression values are printed, variables live until reset.\n"
                     "Available: plugin, shz, jclass, find_class, MethodHook,\n"
                     "UserConfig, AndroidUtilities, get_last_fragment,\n"
                     "run_on_ui_thread, os, sys, json, re, time."),
                   ("1 + 1", "UserConfig.selectedAccount", "get_last_fragment()")),
        "hook": (t("следить за Java-методом", "trace a Java method"),
                 t("hook <Класс> <метод> [число аргументов]\n"
                   "Для org.telegram.messenger пакет можно не писать.\n"
                   "Вызовы смотри через events.",
                   "hook <Class> <method> [arity]\n"
                   "The org.telegram.messenger package may be omitted.\n"
                   "See calls with events."),
                 ("hook MessagesController isPromoDialog", "hook SendMessagesHelper sendMessage 1")),
        "hooks": (t("список хуков", "list hooks"),
                  t("Номер, метод, сколько раз вызван и время.", "Id, method, hit count and timing."),
                  ("hooks",)),
        "unhook": (t("снять хук", "remove a hook"), "unhook <id|all>", ("unhook 1", "unhook all")),
        "events": (t("записанные вызовы", "recorded calls"),
                   t("events [--since N] [--limit N]\nПо умолчанию 30 последних, максимум 200.",
                     "events [--since N] [--limit N]\nLast 30 by default, 200 max."),
                   ("events", "events --limit 5")),
        "status": (t("что доступно: Shizuku, root", "backends: Shizuku, root"),
                   t("JSON со способами выполнения команд.", "JSON with available backends."), ("status",)),
        "ping": (t("проверить плагин", "check the plugin"),
                 t("Отвечает pong и проверяет целостность.", "Replies pong and checks integrity."), ("ping",)),
        "reset": (t("сбросить консоль", "reset the console"),
                  t("Снимает хуки, чистит события и переменные.", "Removes hooks, events and variables."),
                  ("reset",)),
        "clear": (t("очистить экран", "clear the screen"),
                  t("Только вывод терминала.", "Terminal output only."), ("clear",)),
    }
    topic = topic.strip().lower()
    if topic:
        if topic not in docs:
            return t("Нет такой команды: ", "Unknown command: ") + topic
        short, text, examples = docs[topic]
        return "\n".join([f"{topic}: {short}", "", text, "", t("Примеры:", "Examples:")]
                         + ["  " + x for x in examples])
    lines = [t("Терминал fwmCore", "fwmCore terminal"), ""]
    groups = (
        (t("Выполнить", "Run"), ("sh", "python")),
        (t("Отладка Java", "Java debugging"), ("hook", "hooks", "events", "unhook")),
        (t("Служебное", "Service"), ("status", "ping", "reset", "clear")),
    )
    for title, names in groups:
        lines.append(title)
        lines += [f"  {name:<8}{docs[name][0]}" for name in names]
        lines.append("")
    lines.append(t("Подробнее: help <команда>, например help hook",
                   "Details: help <command>, e.g. help hook"))
    lines.append(t("В удалённой сессии: /stop закрывает её", "Remote session: /stop closes it"))
    return "\n".join(lines)


def _namespace_reset():
    global _NS
    _NS = _namespace()


_NS = _namespace()


def _find_methods(class_name, method_name, arity):
    if _find_class is None:
        return []
    candidates = []
    for name in (class_name, "org.telegram.messenger." + class_name):
        try:
            clazz = _find_class(name)
        except Exception:
            clazz = None
        if clazz is not None:
            candidates.append(clazz)
            try:
                extra = clazz.getClass()
                if extra is not None and extra not in candidates:
                    candidates.append(extra)
            except Exception:
                pass
    found = []
    for candidate in candidates:
        current = candidate
        while current is not None and len(found) < 12:
            try:
                methods = current.getDeclaredMethods()
            except Exception:
                methods = []
            for method in methods or []:
                try:
                    if method.getName() != method_name:
                        continue
                    if arity is not None and method.getParameterCount() != arity:
                        continue
                    if method not in found:
                        found.append(method)
                except Exception:
                    continue
            try:
                current = current.getSuperclass()
            except Exception:
                break
    return found


def _install_hook(spec):
    global _SEQ
    parts = spec.split()
    if not parts:
        return i18n.tr("Использование: hook <Класс> <метод> [аргументы]", "Usage: hook <Class> <method> [arity]")
    target = parts[0]
    method_name = parts[1] if len(parts) > 1 else ""
    arity = None
    if len(parts) > 2:
        try:
            arity = int(parts[2])
        except ValueError:
            return i18n.tr("Неверное число аргументов", "Invalid arity")
    if "." in target and not method_name:
        target, _, tail = target.rpartition(".")
        method_name, _, num = tail.partition(":")
        if num.isdigit():
            arity = int(num)
    if not target or not method_name:
        return i18n.tr("Использование: hook <Класс> <метод> [аргументы]", "Usage: hook <Class> <method> [arity]")
    methods = _find_methods(target, method_name, arity)
    if not methods:
        return i18n.tr("Метод не найден: ", "Method not found: ") + f"{target}.{method_name}"
    if _PLUGIN is None:
        return i18n.tr("Плагин не подключён", "Plugin is not attached")
    added = []
    with _LOCK:
        for method in methods:
            _SEQ += 1
            try:
                params = method.getParameterTypes()
                sig = ", ".join(str(p.getSimpleName()) for p in params)
            except Exception:
                sig = "?"
            entry = {
                "id": f"#{_SEQ}",
                "name": f"{target}.{method_name}({sig})",
                "hits": 0,
                "last_ms": 0.0,
                "total_ms": 0.0,
                "args": [],
                "unhook": None,
                "method": method,
            }
            try:
                unhook = _PLUGIN.hook_method(method, TraceHook(entry))
            except Exception as exc:
                return f"hook failed: {exc}"
            if unhook is None:
                return i18n.tr("Не удалось установить хук", "Could not install hook") + f": {entry['name']}"
            entry["unhook"] = unhook
            HOOKS[entry["id"]] = entry
            added.append(f"{i18n.tr('Хук установлен', 'Hooked')} {entry['id']} {entry['name']}")
    return "\n".join(added)


def _unhook(key):
    if key in ("all", "*", "все"):
        ids = list(HOOKS)
    elif key in HOOKS:
        ids = [key]
    else:
        try:
            ids = [k for k in HOOKS if int(k.lstrip("#")) == int(key.lstrip("#"))]
        except ValueError:
            return i18n.tr("Хук не найден", "Hook not found") + f": {key}"
    removed = 0
    with _LOCK:
        for ident in ids:
            entry = HOOKS.pop(ident, None)
            if entry is None:
                continue
            try:
                if _PLUGIN is not None and entry["unhook"] is not None:
                    _PLUGIN.unhook_method(entry["unhook"])
                removed += 1
            except Exception:
                pass
    return i18n.tr("Снято хуков", "Removed hooks") + f": {removed}"


def _list_hooks():
    if not HOOKS:
        return i18n.tr("Хуков нет", "No hooks")
    return "\n".join(
        f"{key}  {e['name']}  ·  {e['hits']} hits  ·  last {e['last_ms']} ms  ·  total {e['total_ms']} ms"
        for key, e in HOOKS.items()
    )


def _list_events(args):
    limit = 30
    since = 0
    i = 0
    while i < len(args):
        if args[i] == "--limit" and i + 1 < len(args):
            try:
                limit = max(1, min(int(args[i + 1]), 200))
            except ValueError:
                pass
            i += 2
        elif args[i] == "--since" and i + 1 < len(args):
            try:
                since = max(0, int(args[i + 1]))
            except ValueError:
                pass
            i += 2
        else:
            i += 1
    selected = [e for e in EVENTS if e["seq"] > since][-limit:]
    if not selected:
        return i18n.tr("Событий нет", "No events")
    return "\n".join(
        f"[{e['time']}] #{e['seq']} {e['id']} {e['method']}  args={e['args']}  -> {e['result']}  ({e['ms']} ms)"
        for e in selected
    )


def reset():
    global _EVENT_SEQ
    count = _unhook("all")
    EVENTS.clear()
    _STARTS.clear()
    _EVENT_SEQ = 0
    _namespace_reset()
    return count + "\n" + i18n.tr("Сессия сброшена", "Session reset")


def _python(code):
    ns = _NS
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                expr = compile(code, "<console>", "eval")
            except SyntaxError:
                exec(compile(code, "<console>", "exec"), ns)
                value = None
            else:
                value = eval(expr, ns)
        text = out.getvalue()
        if value is not None:
            text += repr(value)
        return text.rstrip()
    except BaseException:
        return traceback.format_exc().rstrip()


SHELL_HEADS = frozenset((
    "id", "ls", "cat", "pm", "am", "getprop", "setprop", "dumpsys", "chmod", "chown",
    "ps", "echo", "input", "settings", "logcat", "mkdir", "rm", "cp", "mv", "su", "sh",
    "grep", "find", "head", "tail", "wc", "uname", "whoami", "pwd", "cd", "kill",
))


def execute(line, timeout=shz.TIMEOUT):
    cmd = (line or "").strip()
    if not cmd:
        return ""
    head, _, rest = cmd.partition(" ")
    head = head.lower()
    args = rest.strip().split()
    if head in ("help", "/help"):
        return help_text(rest)
    if head == "ping":
        ver = "?"
        try:
            from . import integrity
            ver = "ok" if integrity.verify()[0] else "modified"
        except Exception:
            pass
        return f"pong · fwmCore · {ver}"
    if head == "hooks":
        return _list_hooks()
    if head == "unhook":
        return _unhook(args[0]) if args else i18n.tr("Использование: unhook <id|all>", "Usage: unhook <id|all>")
    if head == "events":
        return _list_events(args)
    if head == "reset":
        return reset()
    if head == "hook":
        return _install_hook(rest)
    if head == "status":
        return json.dumps(shz.status(), ensure_ascii=False)
    if head == "sh" or cmd.startswith("$") or head in SHELL_HEADS:
        shell = rest if head == "sh" else (cmd[1:].strip() if cmd.startswith("$") else cmd)
        if not shell:
            return i18n.tr("Использование: sh <команда>", "Usage: sh <command>")
        code, output = shz.run(shell, timeout=timeout)
        return f"{output}\n[{shz.last_backend} · exit {code}]".strip()
    if head == "clear":
        return "\x00clear"
    return _python(cmd)
