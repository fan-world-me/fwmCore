"""Удалённый терминал через своего бота. Отвечает только владельцу аккаунта после /auth <ключ>."""
import json
import secrets
import threading
import time
import urllib.request

from .safe import report

IDLE_LIMIT = 30 * 60
_session = None


def _call(token, method, timeout=35, **params):
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(params).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))["result"]


class Session:
    def __init__(self, token, owner, execute):
        self.token = token
        self.owner = int(owner)
        self.execute = execute
        self.key = secrets.token_hex(8)
        self.authed = False
        self.stopped = threading.Event()

    def send(self, text):
        for i in range(0, min(len(text), 12000), 4000):
            _call(self.token, "sendMessage", chat_id=self.owner, text=text[i:i + 4000])

    def handle(self, update):
        message = update.get("message") or {}
        sender = (message.get("from") or {}).get("id")
        if sender != self.owner or (message.get("chat") or {}).get("type") != "private":
            return False
        text = (message.get("text") or "").strip()
        if not text:
            return False
        if not self.authed:
            if text == "/auth " + self.key:
                self.authed = True
                self.send("fwmCore: OK. /stop")
            return self.authed
        if text == "/stop":
            self.stopped.set()
            self.send("fwmCore: stopped")
        else:
            self.send(self.execute(text).replace("\x00", "") or "OK")
        return True

    def loop(self, started):
        try:
            name = _call(self.token, "getMe", 10).get("username", "?")
            old = _call(self.token, "getUpdates", 10, offset=-1, timeout=0)
            offset = old[-1]["update_id"] + 1 if old else 0
        except Exception:
            report("remote start")
            self.stopped.set()
            started(None)
            return
        started(name)
        last = time.monotonic()
        while not self.stopped.is_set():
            if time.monotonic() - last > IDLE_LIMIT:
                self.stopped.set()
                break
            try:
                updates = _call(self.token, "getUpdates", offset=offset, timeout=25)
                for update in updates:
                    offset = update["update_id"] + 1
                    if self.stopped.is_set():
                        break
                    if self.handle(update):
                        last = time.monotonic()
            except Exception:
                report("remote poll")
                self.stopped.wait(3)


def active():
    return _session is not None and not _session.stopped.is_set()


def key():
    return _session.key if active() else None


def start(token, owner, execute, started):
    global _session
    stop()
    _session = Session(token, owner, execute)
    threading.Thread(target=_session.loop, args=(started,), daemon=True).start()
    return _session.key


def stop():
    global _session
    if _session is not None:
        _session.stopped.set()
        _session = None
