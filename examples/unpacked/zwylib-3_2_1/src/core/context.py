import threading
import concurrent.futures
from typing import Any, Callable, Coroutine

from java.lang.reflect import Member
from de.robv.android.xposed import XC_MethodHook

from ..autoupdate.tasks import add_autoupdater_task, remove_autoupdater_task
from ..commands.manager import Dispatcher, command_manager
from ..prefs.entries import SettingEntry, SettingsManager
from ..ui.expandable import ExpandableOption, ExpandableSwitchManager
from ..ui.navigation import DialogPicker, PickedDialogs, TopicKey
from ..utils.async_tools import async_manager
from ..utils.cache import JsonCacheFile
from ..utils.deprecation import deprecate
from ..utils.hook_registry import HookRegistry, Scope
from ..utils.hooks import Hooks
from .locales import locales_controller


class PluginContext:
    def __init__(self, plugin_id: str):
        if not plugin_id or not isinstance(plugin_id, str):
            raise ValueError(f"Invalid plugin id: {plugin_id!r}")
        self.plugin_id = plugin_id
        self.hook_registry = HookRegistry(plugin_id)

    def __repr__(self):
        return f"{self.__class__.__name__}({self.plugin_id!r})"

    def submit(self, coro: Coroutine) -> concurrent.futures.Future:
        return async_manager.submit(coro, owner=self.plugin_id)

    def cancel_tasks(self):
        async_manager.cancel_all_for(self.plugin_id)

    def hook(self, member: Member, xposed_hook: Any | None = None, priority: int | None = None, **kwargs) -> XC_MethodHook.Unhook | None:
        return Hooks.hook(self.plugin_id, member, xposed_hook, priority, **kwargs)

    def hook_before(self, member: Member, callback: Callable, **kwargs) -> XC_MethodHook.Unhook | None:
        return Hooks.hook_before(member, callback, owner=self.plugin_id, **kwargs)

    def hook_after(self, member: Member, callback: Callable, **kwargs) -> XC_MethodHook.Unhook | None:
        return Hooks.hook_after(member, callback, owner=self.plugin_id, **kwargs)

    def hook_replace(self, member: Member, callback: Callable, **kwargs) -> XC_MethodHook.Unhook | None:
        return Hooks.hook_replace(member, callback, owner=self.plugin_id, **kwargs)

    def unhook(self, unhook: XC_MethodHook.Unhook):
        Hooks.unhook(unhook, self.plugin_id)

    def before(self, target, when: Callable[[], bool] | None = None):
        return self.hook_registry.register("before", target, when)

    def after(self, target, when: Callable[[], bool] | None = None):
        return self.hook_registry.register("after", target, when)

    def replace(self, target, when: Callable[[], bool] | None = None):
        return self.hook_registry.register("replace", target, when)

    def on_init(self, target, when: Callable[[], bool] | None = None):
        return self.hook_registry.register("init", target, when)

    def scope(self, target) -> Scope:
        return self.hook_registry.scope(target)

    def install_hooks(self) -> int:
        return self.hook_registry.install()

    def uninstall_hooks(self):
        self.hook_registry.uninstall()

    def dispatcher(self, prefix: str = "default", commands_priority: int = -1) -> Dispatcher:
        return command_manager.get_dispatcher(self.plugin_id, prefix, commands_priority)

    def cache(self, filename: str, default: Any, read_on_init=True, compress=False) -> JsonCacheFile:
        return JsonCacheFile(filename, default, read_on_init, compress, owner=self.plugin_id)

    def setting(self, key: str, default: Any, icon: str | None = None) -> SettingEntry:
        return SettingEntry(key, default, icon, owner=self.plugin_id)

    def get_setting(self, item: str | SettingEntry, default: Any = None) -> Any:
        return SettingsManager.get(self.plugin_id, item, default)

    def set_setting(self, item: str | SettingEntry, value: Any, reload_settings=True):
        SettingsManager.set(self.plugin_id, item, value, reload_settings)

    def remove_setting(self, key: str):
        SettingsManager.remove_setting(key, self.plugin_id)

    def reload_settings(self):
        SettingsManager.reload(self.plugin_id)

    def expandable_switch(self, text: str, options: list[ExpandableOption]) -> list:
        return ExpandableSwitchManager.generate(text, options, owner=self.plugin_id)

    async def pick_dialogs(self, pre_picked: list[int] | None = None, chats_only=False) -> PickedDialogs:
        return await DialogPicker.pick_dialogs(pre_picked, chats_only, owner=self.plugin_id)

    async def pick_chat(self, groups=True, channels=True, topics=False) -> TopicKey:
        return await DialogPicker.pick_chat(groups, channels, topics, owner=self.plugin_id)

    def add_autoupdater_task(self, channel_id: int, message_id: int):
        add_autoupdater_task(channel_id, message_id, plugin_id=self.plugin_id)

    def remove_autoupdater_task(self):
        remove_autoupdater_task(self.plugin_id)

    def add_locale_listener(self, listener: Callable[[], None]):
        locales_controller.add_listener(listener, self.plugin_id)

    def remove_locale_listener(self, listener: Callable[[], None]):
        locales_controller.remove_listener(listener, self.plugin_id)


def plugin_context(plugin_id: str) -> PluginContext:
    with contexts_lock:
        context = contexts.get(plugin_id)
        if context is None:
            context = contexts[plugin_id] = PluginContext(plugin_id)
        return context


def forget_context(plugin_id: str):
    with contexts_lock:
        contexts.pop(plugin_id, None)


@deprecate("zwylib.plugin_context(plugin_id)", name="zwylib.for_plugin(plugin_id)")
def for_plugin(plugin_id: str) -> PluginContext:
    return plugin_context(plugin_id)


contexts: dict[str, PluginContext] = {}
contexts_lock = threading.Lock()
