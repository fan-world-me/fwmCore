import time
import threading
from dataclasses import dataclass, asdict, field
from typing import Callable

from ..core.locales import locales_controller
from ..core.meta import __id__
from ..utils.cache import JsonCacheFile
from ..utils.logs import au_logger
from .files import pick_language


def default_history() -> dict:
    return {"installed": [], "pending": {}, "blocked": {}, "snoozed": {}, "explained": False}


@dataclass
class UpdateEntry:
    plugin_id: str
    name: str
    old_version: str
    new_version: str
    text: str | dict[str, str] = ""
    timestamp: int = field(default_factory=lambda: int(time.time()))
    seen: bool = False
    file_path: str | None = None
    edit_date: int | None = None
    unverified: bool = False
    reason: str | None = None
    required: str | None = None
    current: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> "UpdateEntry | None":
        try:
            known = {key: data[key] for key in cls.__dataclass_fields__ if key in data}
            return cls(**known)
        except TypeError:
            return None

    def localized_text(self) -> str:
        return pick_language(self.text, locales_controller.get_current_locale()).strip()


class UpdateHistory:
    def __init__(self):
        self.storage = JsonCacheFile("zwylib_au__history", default_history(), owner=__id__)
        self.lock = threading.RLock()
        self.listeners: list[Callable[[], None]] = []

    def add_listener(self, listener: Callable[[], None]):
        if listener not in self.listeners:
            self.listeners.append(listener)

    def remove_listener(self, listener: Callable[[], None]):
        if listener in self.listeners:
            self.listeners.remove(listener)

    def unseen_installed(self) -> list[UpdateEntry]:
        return [entry for entry in self.installed() if not entry.seen]

    def installed(self) -> list[UpdateEntry]:
        with self.lock:
            entries = [UpdateEntry.from_dict(item) for item in self.data()["installed"]]
        return [entry for entry in entries if entry is not None and not entry.unverified]

    def data(self) -> dict:
        content = self.storage.content
        if not isinstance(content, dict):
            content = self.storage.content = default_history()
        for key, value in default_history().items():
            content.setdefault(key, value)
        return content

    def record_installed(self, entry: UpdateEntry):
        with self.lock:
            installed = [item for item in self.data()["installed"] if item.get("plugin_id") != entry.plugin_id or item.get("seen")]
            installed.append(asdict(entry))
            self.data()["installed"] = installed[-MAX_INSTALLED:]
            self.data()["pending"].pop(entry.plugin_id, None)
            self.data()["blocked"].pop(entry.plugin_id, None)
            self.save()
        au_logger.debug(f"Recorded update of '{entry.plugin_id}' {entry.old_version} -> {entry.new_version}.")

    def save(self):
        self.storage.write()
        for listener in list(self.listeners):
            try:
                listener()
            except Exception:
                au_logger.error("Update history listener failed:", exc_info=True)

    def forget_installed(self, plugin_id: str, new_version: str):
        with self.lock:
            content = self.data()
            content["installed"] = [
                item for item in content["installed"]
                if not (item.get("plugin_id") == plugin_id and item.get("new_version") == new_version)
            ]
            self.save()

    def verify_unconfirmed(self, plugin_id: str, current_version: str):
        with self.lock:
            content = self.data()
            changed = False
            kept = []
            for item in content["installed"]:
                if item.get("plugin_id") == plugin_id and item.get("unverified"):
                    changed = True
                    if item.get("new_version") != current_version:
                        continue
                    item["unverified"] = False
                kept.append(item)
            if changed:
                content["installed"] = kept
                self.save()

    def add_pending(self, entry: UpdateEntry) -> bool:
        with self.lock:
            content = self.data()
            if content["snoozed"].get(entry.plugin_id) == entry.new_version:
                return False
            current = content["pending"].get(entry.plugin_id)
            if current and current.get("new_version") == entry.new_version and current.get("file_path") == entry.file_path:
                return False
            content["pending"][entry.plugin_id] = asdict(entry)
            self.save()
        au_logger.debug(f"Update of '{entry.plugin_id}' {entry.old_version} -> {entry.new_version} is waiting for the user.")
        return True

    def record_blocked(self, entry: UpdateEntry) -> bool:
        with self.lock:
            blocked = self.data()["blocked"]
            current = blocked.get(entry.plugin_id)
            same = current is not None and all(
                current.get(key) == getattr(entry, key) for key in ("new_version", "reason", "required", "current")
            )
            if same:
                return False
            blocked[entry.plugin_id] = asdict(entry)
            self.save()
        au_logger.info(f"Update of '{entry.plugin_id}' {entry.old_version} -> {entry.new_version} was not installed: {entry.reason}.")
        return True

    def blocked(self, include_seen=True) -> list[UpdateEntry]:
        with self.lock:
            entries = [UpdateEntry.from_dict(item) for item in self.data()["blocked"].values()]
        return [entry for entry in entries if entry is not None and (include_seen or not entry.seen)]

    def remove_blocked(self, plugin_id: str):
        with self.lock:
            if self.data()["blocked"].pop(plugin_id, None) is not None:
                self.save()

    def remove_pending(self, plugin_id: str):
        with self.lock:
            if self.data()["pending"].pop(plugin_id, None) is not None:
                self.save()

    def drop_stale_pending(self, installed_versions: dict[str, str | None], is_newer: Callable[[str, str], bool | None]):
        with self.lock:
            changed = False
            for section in (self.data()["pending"], self.data()["blocked"]):
                stale = [
                    plugin_id for plugin_id, item in section.items()
                    if installed_versions.get(plugin_id) is None or is_newer(item.get("new_version"), installed_versions[plugin_id]) is False
                ]
                for plugin_id in stale:
                    section.pop(plugin_id, None)
                changed = changed or bool(stale)
            if changed:
                self.save()

    def pending(self, include_seen=True) -> list[UpdateEntry]:
        with self.lock:
            content = self.data()
            snoozed = content["snoozed"]
            entries = [UpdateEntry.from_dict(item) for item in content["pending"].values()]
        return [
            entry for entry in entries
            if entry is not None and snoozed.get(entry.plugin_id) != entry.new_version and (include_seen or not entry.seen)
        ]

    def snooze_pending(self):
        with self.lock:
            content = self.data()
            for plugin_id, item in content["pending"].items():
                content["snoozed"][plugin_id] = item.get("new_version")
            self.save()

    def mark_all_seen(self):
        with self.lock:
            content = self.data()
            for item in content["installed"]:
                item["seen"] = True
            for item in (*content["pending"].values(), *content["blocked"].values()):
                item["seen"] = True
            self.save()

    def is_explained(self) -> bool:
        with self.lock:
            return bool(self.data()["explained"])

    def mark_explained(self):
        with self.lock:
            if not self.data()["explained"]:
                self.data()["explained"] = True
                self.storage.write()

    def clear(self):
        with self.lock:
            self.storage.content = default_history()
            self.save()


MAX_INSTALLED = 30
update_history = UpdateHistory()
