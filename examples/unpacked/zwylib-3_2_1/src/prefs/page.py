import logging

from android_utils import copy_to_clipboard
from ui.settings import Header, Text, Divider, Custom

from ..autoupdate.config import autoupdate_config
from ..autoupdate.scheduler import start_autoupdater, stop_autoupdater
from ..core.locales import L
from ..core import state
from ..ui.bulletin import bulletin
from ..ui.plugin_cells import plugin_cell_setting_factory_instance
from ..ui.updates_pill import refresh_updates_pill
from ..ui.updates_sheet import UpdatesSheet
from ..utils.logs import format_exc_from, logger
from ..utils.plugin import does_plugin_uses_zwylib_autoupdater, PluginRegistry
from .entries import S


class PrefsGenerator:
    @classmethod
    def generate_entries(cls) -> list:
        try:
            stuff = [
                cls.gen_autoupdate(),
                cls.gen_dev()
            ]
            return [item for sublist in stuff for item in sublist]
        except Exception as e:
            logger.error("An error occurred while generating settings:", exc_info=True)
            return [
                Divider(f"{L.settings_generation_error}\n{e}"),
                Text(
                    text=L.copy_full_traceback,
                    icon="msg_copy",
                    on_click=lambda _: copy_to_clipboard(format_exc_from(e))
                )
            ]

    @classmethod
    def gen_autoupdate(cls) -> list:
        def force_update_check_onclick():
            if not state.autoupdater:
                bulletin.show_error(L.au_not_initialised)
                return
            state.autoupdater.force_update_check()
            bulletin.show_info(L.force_update_check_started)

        entries: list = [
            Header(L.autoupdater_header),
            S.enable_autoupdates.as_switch(
                text=L.enable_autoupdates_title,
                subtext=L.enable_autoupdates_hint,
                on_change=lambda enabled: start_autoupdater() if enabled else stop_autoupdater()
            ),
        ]

        if not S.enable_autoupdates.get():
            entries.append(Divider())
            return entries

        return [
            *entries,
            S.autoupdate_timeout.as_input(
                text=L.autoupdate_timeout_title,
                subtext=L.autoupdate_timeout_hint,
            ),
            Text(
                text=L.force_update_check,
                icon="msg_photo_switch2",
                accent=True,
                on_click=lambda _: force_update_check_onclick()
            ),
            Divider(),
            S.au_ask_before_install.as_switch(
                text=L.au_ask_title,
                subtext=L.au_ask_hint,
            ),
            S.au_show_pill.as_switch(
                text=L.au_pill_setting_title,
                subtext=L.au_pill_setting_hint,
                on_change=lambda _: refresh_updates_pill(),
            ),
            Divider(),
            Text(
                text=L.au_updates_title,
                subtext=L.au_updates_hint,
                icon="msg_recent",
                on_click=lambda _: UpdatesSheet.show(),
                link_alias="au_updates",
            ),
            Text(
                text=L.prefs_manage_au_tasks,
                subtext=L.prefs_manage_au_tasks_hint,
                icon="msg_list",
                create_sub_fragment=lambda: cls.gen_autoupdate_sub(),
                link_alias="au_tasks",
            ),
            Divider(),
        ]

    @classmethod
    def gen_autoupdate_sub(cls):
        plugins = PluginRegistry.get_plugins()
        if not plugins:
            return [Text(L.no_plugins_using_zwylib_autoupdater_found)]

        active_plugins = {
            p_id: p for p_id, p in plugins.items()
            if does_plugin_uses_zwylib_autoupdater(p_id) and PluginRegistry.is_plugin_loaded_or_loading(p_id)
        }

        if not active_plugins:
            return [Text(L.no_plugins_using_zwylib_autoupdater_found)]

        enabled_cells = []
        disabled_cells = []

        for plugin_id, plugin in active_plugins.items():
            cell = Custom(factory=plugin_cell_setting_factory_instance, factory_args=plugin)
            if autoupdate_config.is_autoupdate_on(plugin_id):
                enabled_cells.append(cell)
            else:
                disabled_cells.append(cell)

        entries = []

        if enabled_cells:
            entries += [Header(L.prefs_au_enabled_header), *enabled_cells, Divider()]

        if disabled_cells:
            entries += [Header(L.prefs_au_disabled_header), *disabled_cells, Divider()]

        if isinstance(entries[-1], Divider):
            entries.pop(-1)
        entries.append(Divider(L.prefs_au_tasks_hint))

        return entries

    @classmethod
    def gen_dev(cls) -> list:
        def switch_debug_mode(enabled: bool):
            logger.setLevel(logging.DEBUG if enabled else logging.INFO)
            logger.info(f"Set '{logging.getLevelName(logger.level)}' level.")

        def wipe_ts_db(_):
            autoupdate_config.wipe_timestamp_storage()
            bulletin.show_success(L.timestamp_storage_wiped)

        entries: list = [
            Header(L.dev_header),
            S.debug_mode.as_switch(
                text=L.debug_mode_title,
                subtext=L.debug_mode_hint,
                on_change=switch_debug_mode,
            )
        ]

        if not S.debug_mode.get():
            return entries + [Divider()]

        entries.extend([
            S.disable_ts_check.as_switch(
                text=L.disable_ts_check_title,
            ),
            Text(
                text=L.wipe_ts_storage_title,
                on_click=wipe_ts_db,
            ),
            Divider(),
        ])

        return entries
