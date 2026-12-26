from typing import Callable, Any

import plugin_settings
from ui.settings import Switch, Input, Selector

from com.exteragram.messenger.plugins import PluginsController

from ..core.meta import __id__, T, get_plugin_id_from_stack
from ..ui.bulletin import bulletin
from ..utils.async_tools import safe_call
from ..utils.logs import logger


class SettingEntry:
    def __init__(self, key: str, default: Any, icon: str | None = None, *, owner: str | None = None):
        self.key = key
        self.default = default
        self.icon = icon
        self.plugin_id = owner or get_plugin_id_from_stack(__id__)

    def safe_get(self, factory: Callable[[Any], T], bulletin_text: str = None, log_text: str = None) -> T:
        try:
            return factory(self.get())
        except Exception:
            logger.error(log_text or f"Error getting setting '{self.key}', using default instead. Trace:", exc_info=True)
            if bulletin_text and (self.plugin_id, self.key) not in reported_broken_settings:
                reported_broken_settings.add((self.plugin_id, self.key))
                bulletin.show_error(bulletin_text)
            return factory(self.default)

    def get(self) -> Any:
        return SettingsManager.get(self.plugin_id, self)

    def set(self, value: Any):
        SettingsManager.set(self.plugin_id, self.key, value)

    def as_input(self, **kwargs) -> Input:
        return self.bind(Input, **kwargs)

    def bind(self, component_cls, **kwargs):
        if callable(on_change := kwargs.get("on_change")):
            kwargs["on_change"] = lambda value, callback=on_change: safe_call(callback, value)

        kwargs["key"] = self.key
        kwargs["default"] = self.default
        if self.icon:
            kwargs["icon"] = self.icon
        return component_cls(**kwargs)

    def as_selector(self, **kwargs) -> Selector:
        return self.bind(Selector, **kwargs)

    def as_switch(self, **kwargs) -> Switch:
        return self.bind(Switch, **kwargs)


class S:
    autoupdate_timeout = SettingEntry("autoupdate_timeout", "600", icon="msg2_autodelete")
    enable_autoupdates = SettingEntry("enable_autoupdates", True, icon="msg_download")
    disable_ts_check = SettingEntry("disable_ts_check", False, icon="msg_recent")
    debug_mode = SettingEntry("debug_mode", False, icon="msg_log")
    au_ask_before_install = SettingEntry("au_ask_before_install", False, icon="msg_help")
    au_show_pill = SettingEntry("au_show_pill", True, icon="msg_notifications")


class SettingsManager:
    @classmethod
    def get(cls, plugin_id: str, item: str | SettingEntry, default: T | None = None) -> T | None:
        if isinstance(item, SettingEntry):
            return plugin_settings.get_setting(plugin_id, item.key, item.default)
        return plugin_settings.get_setting(plugin_id, item, default)

    @classmethod
    def set(cls, plugin_id: str, item: str | SettingEntry, value: Any, reload_settings=True):
        key = item.key if isinstance(item, SettingEntry) else item
        plugin_settings.set_setting(plugin_id, key, value)
        if reload_settings:
            cls.reload(plugin_id)

    @classmethod
    def reload(cls, plugin_id: str = None):
        plugin_id = plugin_id or get_plugin_id_from_stack(__id__)
        PluginsController.getInstance().loadPluginSettings(plugin_id)

    @classmethod
    def remove_setting(cls, key: str, plugin_id: str = None):
        plugin_id = plugin_id or get_plugin_id_from_stack(__id__)
        settings = dict(plugin_settings.get_all_settings(plugin_id) or {})
        if key in settings:
            del settings[key]
            plugin_settings.set_all_settings(plugin_id, settings)


reported_broken_settings = set()
