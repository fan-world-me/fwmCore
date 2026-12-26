from dataclasses import dataclass, field
from typing import Callable

from android_utils import OnClickListener
from ui.settings import Custom, Text

from java import cast
from org.telegram.ui.Cells import TextCheckCell2
from org.telegram.ui.Components import UItem

from ..core.locales import L
from ..core.meta import __id__, get_plugin_id_from_stack
from ..prefs.entries import SettingEntry, SettingsManager
from ..utils.async_tools import safe_call
from ..utils.logs import logger


@dataclass
class ExpandableOption:
    text: str
    settings_entry: SettingEntry
    on_toggle: Callable[[bool], None] | None = None

    def toggle(self):
        self.set_value(not self.settings_entry.get())

    def set_value(self, value: bool):
        self.apply_value(value, reload_settings=True)

    def apply_value(self, value: bool, reload_settings: bool):
        SettingsManager.set(self.settings_entry.plugin_id, self.settings_entry, value, reload_settings=reload_settings)
        safe_call(self.on_toggle, value)

    def as_settings_option(self) -> Custom:
        return Custom(
            item=UItem.asRoundCheckbox(-1, self.text).setChecked(self.settings_entry.get()).pad(),
            on_click=lambda _, opt=self: opt.toggle(),
        )


@dataclass
class ExpandableSwitchDispatcher:
    main_switch_text: str
    connected_options: list[ExpandableOption]
    plugin_id: str
    collapsed: bool = field(default=True, init=False)

    def generate_option_list(self) -> list[Custom]:
        try:
            selected, total = self.get_selected_count(), len(self.connected_options)
            entries = [
                Custom(
                    item=UItem.asExteraExpandableSwitch(
                        -1, self.main_switch_text,
                        f"{selected}/{total}",
                        OnClickListener(lambda _: self.toggle_all())
                    ).setCollapsed(self.collapsed).setChecked(selected == total),
                    on_click=self.toggle_collapsed,
                )
            ]

            if self.collapsed:
                return entries

            entries += [i.as_settings_option() for i in self.connected_options]
            return entries
        except Exception:
            logger.error(f"Failed to build the '{self.main_switch_text}' group of '{self.plugin_id}':", exc_info=True)
            return [Text(text=L.settings_group_error(name=self.main_switch_text), icon="msg_report")]

    def get_selected_count(self, force=False) -> int:
        return len([opt for opt in self.connected_options if opt.settings_entry.get() or force])

    def toggle_all(self):
        checked = not self.is_selected_all()
        for option in self.connected_options:
            option.apply_value(checked, reload_settings=False)
        SettingsManager.reload(self.plugin_id)

    def is_selected_all(self) -> bool:
        return self.get_selected_count() == self.get_selected_count(force=True)

    def toggle_collapsed(self, view):
        self.collapsed = not self.collapsed
        cast(TextCheckCell2, view).setCollapsed(self.collapsed)
        SettingsManager.reload(self.plugin_id)


class ExpandableSwitchManager:
    hub: dict[tuple[str, str], ExpandableSwitchDispatcher] = {}

    @classmethod
    def generate(cls, main_switch_text: str, connected_options: list[ExpandableOption], *, owner: str | None = None) -> list[Custom]:
        plugin_id = owner or get_plugin_id_from_stack(__id__)
        key = (plugin_id, main_switch_text)
        dispatcher = cls.hub.get(key)
        if dispatcher is None:
            dispatcher = cls.hub[key] = ExpandableSwitchDispatcher(main_switch_text, connected_options, plugin_id)
        else:
            dispatcher.connected_options = connected_options
        return dispatcher.generate_option_list()

    @classmethod
    def forget(cls, plugin_id: str):
        for key in [key for key in cls.hub if key[0] == plugin_id]:
            del cls.hub[key]
