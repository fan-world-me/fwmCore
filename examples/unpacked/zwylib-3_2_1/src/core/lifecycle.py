import threading

from android_utils import run_on_ui_thread
from client_utils import run_on_queue

from com.exteragram.messenger.plugins import PluginsController

from ..autoupdate.tasks import remove_autoupdater_task, has_autoupdater_task
from ..commands.manager import command_manager
from ..prefs.entries import SettingsManager
from ..ui.bulletin import bulletin
from ..ui.expandable import ExpandableSwitchManager
from ..ui.plugin_cells import CELL_CACHE
from ..utils.async_tools import async_manager
from ..utils.hooks import Hooks, Reflection
from ..utils.logs import logger
from ..utils.plugin import does_plugin_require_zwylib, PluginRegistry, PluginInstaller, get_app_running_ms, is_plugin_loading, is_zwylib_disabled, mark_plugin_loading, schedule_disabled_check
from .companion import companion
from .context import forget_context
from .locales import L, locales_controller
from .meta import LIB_NAME, __id__


def schedule_stale_start_check(plugin):
    timer = threading.Timer(STALE_START_CHECK_DELAY_S, notify_if_started_stale, args=(plugin,))
    timer.daemon = True
    timer.start()


def notify_if_started_stale(plugin):
    if not plugin.stop_event.is_set() or companion.module.restart_notice_shown or is_zwylib_disabled():
        return
    companion.module.restart_notice_shown = True
    logger.warning(f"{LIB_NAME} was started inside another plugin's lifecycle, restart the app to finish the update.")
    run_on_ui_thread(lambda: bulletin.show_info(L.restart_to_finish_update))


def refresh_language_hook(_):
    logger.debug("Refreshing locale...")
    locales_controller.refresh_locale()
    for plugin_id in [__id__, *locales_controller.subscribed_plugins()]:
        try:
            SettingsManager.reload(plugin_id)
        except Exception:
            logger.error(f"Failed to reload settings of '{plugin_id}':", exc_info=True)


def reload_plugins_require_zwylib():
    if not (plugins := PluginRegistry.get_plugins()):
        return

    if get_app_running_ms() < RELOAD_SKIP_UPTIME_MS:
        logger.debug("Reload of plugins requiring", LIB_NAME, "was skipped: the app has just started.")
        return

    logger.debug("Reloading plugins requiring", LIB_NAME)

    for plugin_id, plugin in plugins.items():
        try:
            if plugin_id == __id__:
                continue
            if not plugin.isEnabled() and not is_waiting_for_zwylib(plugin):
                continue
            if not does_plugin_require_zwylib(plugin_id):
                continue

            run_on_queue(lambda pid=plugin_id: PluginInstaller.reload_plugin(pid), delay=RELOAD_DELAY_MS)
            logger.debug("Planned reload of", repr(plugin_id))
        except Exception:
            logger.error(f"Failed to plan reload of '{plugin_id}':", exc_info=True)


def is_waiting_for_zwylib(plugin) -> bool:
    error = plugin.getError()
    message = error.getMessage() if error is not None else None
    return bool(message) and "zwylib" in str(message).lower()


def install_lifecycle_hooks() -> list:
    missing = []

    cleanup_method = Reflection.find_method_by_args_count(PluginsController.getClass(), "cleanupPlugin", 1)
    if cleanup_method is None or not Hooks.hook_after(cleanup_method, on_cleanup_plugin_hook):
        missing.append("PluginsController.cleanupPlugin")

    engines = PluginRegistry.get_engines()
    for engine_key in engines.keySet().toArray():
        method = Reflection.find_method_by_args_count(engines.get(engine_key).getClass(), "setPluginEnabled", 3)
        if method is None:
            missing.append(f"{engine_key}.setPluginEnabled")
            continue
        if not Hooks.hook_before(method, on_engine_set_enabled_before):
            missing.append(f"{engine_key}.setPluginEnabled (before)")
        if not Hooks.hook_after(method, on_engine_set_enabled_after):
            missing.append(f"{engine_key}.setPluginEnabled (after)")

    return missing


def on_cleanup_plugin_hook(param):
    plugin_id = param.args[0]
    if plugin_id and plugin_id != __id__:
        perform_cleanup(str(plugin_id))


def perform_cleanup(plugin_id: str):
    async_manager.cancel_all_for(plugin_id)
    if has_autoupdater_task(plugin_id):
        remove_autoupdater_task(plugin_id)
    command_manager.remove_dispatcher(plugin_id)
    locales_controller.unsubscribe_from_refresh(plugin_id)
    ExpandableSwitchManager.forget(plugin_id)
    if not is_plugin_loading(plugin_id):
        forget_context(plugin_id)
    CELL_CACHE.pop(plugin_id, None)

    logger.debug("Performed cleanup for", repr(plugin_id))


def on_engine_set_enabled_before(param):
    if param.args[1]:
        mark_plugin_loading(str(param.args[0]), True)
    elif str(param.args[0]) == __id__:
        schedule_disabled_check()


def on_engine_set_enabled_after(param):
    mark_plugin_loading(str(param.args[0]), False)


RELOAD_SKIP_UPTIME_MS = 15 * 1000
STALE_START_CHECK_DELAY_S = 1.5
RELOAD_DELAY_MS = 2000
