from ..core.meta import __id__
from ..prefs.entries import SettingsManager
from ..utils.cache import JsonCacheFile
from ..utils.logs import logger


def toggle_plugin_autoupdates(pid: str):
    autoupdate_config.toggle_autoupdate(pid)
    SettingsManager.reload()


class AutoUpdateConfig:
    def __init__(self):
        self.storage = JsonCacheFile("zwylib_au__config", {}, owner=__id__)

    def flush(self):
        self.storage.flush()

    def toggle_autoupdate(self, plugin_id: str):
        self.enable_autoupdate(plugin_id, not self.is_autoupdate_on(plugin_id))

    def enable_autoupdate(self, plugin_id: str, enabled: bool):
        self.update_key(plugin_id, "autoupdates", enabled, deferred=True)
        logger.debug(f"{'Enabled' if enabled else 'Disabled'} autoupdates for '{plugin_id}'.")

    def update_key(self, plugin_id: str, key: str, value, deferred=False):
        self.storage.content.setdefault(plugin_id, {})[key] = value
        if deferred:
            self.storage.write_later()
        else:
            self.storage.write()

    def is_autoupdate_on(self, plugin_id: str) -> bool:
        return self.storage.content.get(plugin_id, {}).get("autoupdates", True)

    def get_last_seen(self, task) -> int | None:
        config = self.storage.content.get(task.plugin_id, {})
        seen = config.get("seen")
        if seen is None:
            return config.get("last_updated")
        return seen.get(task_key(task))

    def set_last_seen(self, task, edit_date: int):
        config = self.storage.content.setdefault(task.plugin_id, {})
        config.pop("last_updated", None)
        config.setdefault("seen", {})[task_key(task)] = edit_date
        self.storage.write()

    def reset_seen(self, plugin_id: str):
        config = self.storage.content.get(plugin_id, {})
        if "seen" in config or "last_updated" in config:
            config.pop("seen", None)
            config.pop("last_updated", None)
            self.storage.write()

    def forget(self, plugin_id: str):
        if self.storage.content.pop(plugin_id, None) is not None:
            self.storage.write_later()

    def wipe_timestamp_storage(self):
        for plugin_config in self.storage.content.values():
            plugin_config.pop("seen", None)
            plugin_config.pop("last_updated", None)
        self.storage.write()
        logger.debug("Timestamp storage was wiped.")


def task_key(task) -> str:
    return f"{task.channel_id}:{task.message_id}"


autoupdate_config = AutoUpdateConfig()
