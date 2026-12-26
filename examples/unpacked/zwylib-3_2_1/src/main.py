import logging
import sys

from client_utils import run_on_queue
from base_plugin import BasePlugin, HookResult, HookStrategy

from org.telegram.messenger import LocaleController

for module_name in [name for name in sys.modules if name == "zwylib" or name.startswith("zwylib.")]:
    del sys.modules[module_name]

from zwylib.src.autoupdate.history import update_history
from zwylib.src.autoupdate.config import autoupdate_config
from zwylib.src.autoupdate.scheduler import start_autoupdater, stop_autoupdater
from zwylib.src.commands.builtin import register_zwylib_commands
from zwylib.src.commands.manager import command_manager
from zwylib.src.core.lifecycle import schedule_stale_start_check, install_lifecycle_hooks, refresh_language_hook, reload_plugins_require_zwylib
from zwylib.src.core.meta import __id__, __version__
from zwylib.src.prefs.entries import S
from zwylib.src.prefs.page import PrefsGenerator
from zwylib.src.ui.plugin_cells import CELL_CACHE, unregister_cell_factory
from zwylib.src.ui.updates_pill import install_updates_pill, uninstall_updates_pill
from zwylib.src.utils.async_tools import async_manager
from zwylib.src.utils.hooks import Hooks, Reflection
from zwylib.src.utils.logs import logger, cmd_logger
from zwylib.src.utils.traces import TraceCollapser


own_modules = {}
SEND_MESSAGE_HOOK_PRIORITY = 999
SEND_MESSAGE_HANDLERS = (
    command_manager.handle_send_message_hook,
    TraceCollapser.handle_send_message_hook,
)


def run_step(name: str, step):
    try:
        step()
    except Exception:
        logger.error(f"Step '{name}' failed:", exc_info=True)


def start_command_manager():
    command_manager.mark_as_not_temporal()
    command_manager.load_pending_commands()
    register_zwylib_commands()
    cmd_logger.debug("Command manager registered.")


def install_hooks():
    missing = install_lifecycle_hooks()

    language_method = Reflection.find_max_args_method(LocaleController.getClass(), "applyLanguage")
    if language_method is None or not Hooks.hook_after(language_method, refresh_language_hook):
        missing.append("LocaleController.applyLanguage")

    if not install_updates_pill():
        missing.append("DialogsActivity.updateDialogsHint")

    if missing:
        logger.error("Hooks were not installed, related features will not work:", ", ".join(missing))
    else:
        logger.debug("Hooked.")


def stop_command_manager():
    command_manager.remove_dispatcher(__id__)
    command_manager.save_commands_as_pending()
    command_manager.unregister_all()
    logger.debug("Commands cached.")


class ZwyLib(BasePlugin):
    def on_plugin_load(self):
        for module_name, module in own_modules.items():
            sys.modules[module_name] = module
        own_modules.clear()

        logger.setLevel(logging.DEBUG if S.debug_mode.get() else logging.INFO)
        run_step("update history", lambda: update_history.verify_unconfirmed(__id__, __version__))

        if S.enable_autoupdates.get():
            run_step("autoupdater", start_autoupdater)
        run_step("commands", start_command_manager)
        run_step("send message hook", lambda: self.add_on_send_message_hook(priority=SEND_MESSAGE_HOOK_PRIORITY))
        run_step("hooks", install_hooks)
        run_step("reload dependents", lambda: run_on_queue(reload_plugins_require_zwylib))
        run_step("stale start check", lambda: schedule_stale_start_check(self))

        logger.info("Loaded.")

    def on_plugin_unload(self):
        run_step("updates pill", uninstall_updates_pill)
        run_step("autoupdate config", autoupdate_config.flush)
        run_step("autoupdater", stop_autoupdater)
        run_step("async manager", async_manager.shutdown)
        run_step("commands", stop_command_manager)
        run_step("cells cache", CELL_CACHE.clear)
        run_step("cells factory", unregister_cell_factory)

        logger.info("Unloaded.")

        for module_name in [name for name in sys.modules if name == __id__ or name.startswith(__id__ + ".")]:
            own_modules[module_name] = sys.modules.pop(module_name)

    def create_settings(self):
        return PrefsGenerator.generate_entries()

    def on_send_message_hook(self, account, params) -> HookResult:
        for handler in SEND_MESSAGE_HANDLERS:
            try:
                result = handler(params, account)
            except Exception:
                logger.error(f"Send message handler {handler.__qualname__} failed:", exc_info=True)
                continue

            if result is not None and result.strategy != HookStrategy.DEFAULT:
                return result
        return HookResult()
