from typing import Callable, Any

from org.telegram.messenger import LocaleController

from ..utils.deprecation import deprecate
from ..utils.logs import logger
from .meta import LIB_NAME, __id__, get_plugin_id_from_stack


def east_slavic_plural(number: int) -> int:
    if number % 10 == 1 and number % 100 != 11:
        return 0
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return 1
    return 2


def polish_plural(number: int) -> int:
    if number == 1:
        return 0
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return 1
    return 2


def czech_plural(number: int) -> int:
    if number == 1:
        return 0
    if 2 <= number <= 4:
        return 1
    return 2


def lithuanian_plural(number: int) -> int:
    if 11 <= number % 100 <= 19:
        return 2
    if number % 10 == 1:
        return 0
    if number % 10 >= 2:
        return 1
    return 2


class SmartString(str):
    def __call__(self, **kwargs):
        try:
            return self.format(**kwargs)
        except (KeyError, IndexError, ValueError) as e:
            logger.warning(f"Failed to format locale string {str(self)!r}: {e!r}")
            return self


class Locales:
    def __init__(self, locales: dict[str, dict[str, str]], controller: "LocalesController | None" = None):
        self.missing_keys = set()
        self.controller = controller if controller is not None else locales_controller

        for language_code, locales_dict in locales.items():
            setattr(self, language_code, locales_dict)

        if "en" in locales:
            self.default = locales["en"]
        elif locales:
            self.default = locales[next(iter(locales))]
        else:
            self.default = {}

    def __getattr__(self, key: str) -> str | SmartString | list[str]:
        if key.startswith("__") and key.endswith("__"):
            raise AttributeError(key)
        return self.get(key)

    def get(self, key: str, dictionary: dict[str, str] | None = None) -> str | SmartString | list[str]:
        if dictionary is None:
            _, dictionary = self.get_current_dictionary()

        if not isinstance(dictionary, dict):
            dictionary = self.default

        val = dictionary.get(key)
        if val is None:
            val = self.get_from_default(key)

        if isinstance(val, str) and "{" in val and "}" in val:
            return SmartString(val)
        return val

    def get_current_dictionary(self) -> tuple[str, dict[str, str]]:
        return self.get_dictionary(None)

    def get_dictionary(self, locale: str | None) -> tuple[str, dict[str, str]]:
        lang = locale or self.controller.get_current_locale()
        dictionary = self.__dict__.get(lang, self.default)
        if not isinstance(dictionary, dict):
            dictionary = self.default
        return lang, dictionary

    def get_from_default(self, key: str) -> str:
        if key in self.default:
            return self.default[key]

        if key not in self.missing_keys:
            self.missing_keys.add(key)
            logger.warning(f"Missing locale key {key!r}.")
        return key

    def __call__(self, key: str, *args, default: str | None = None, locale: str | None = None, **kwargs) -> Any:
        value = self.get_with_locale(key, default, locale)
        if not isinstance(value, str):
            return value
        value = str(value)
        if not args and not kwargs:
            return value
        try:
            return value.format(*args, **kwargs)
        except (KeyError, IndexError, ValueError) as e:
            logger.warning(f"Failed to format locale string {value!r}: {e!r}")
            return value

    def get_with_locale(self, key: str, default: Any = None, locale: str | None = None) -> str | SmartString | list[str]:
        _, dictionary = self.get_dictionary(locale)
        if default is not None and key not in dictionary and key not in self.default:
            return default
        return self.get(key, dictionary)

    @deprecate("L.pluralize(number, key)", name="L.plural(key, number)")
    def plural(self, key: str, number: int) -> str:
        return self.pluralize(number, key)

    def pluralize(self, number: int, key: str, locale: str | None = None) -> str:
        lang, dictionary = self.get_dictionary(locale)

        forms = dictionary.get(key)
        if forms is None:
            forms = self.get_from_default(key)
        if not isinstance(forms, list):
            return str(forms)
        return self.get_plural_form(number, forms, lang)

    @staticmethod
    def get_plural_form(number: int, forms: list, lang: str) -> str:
        number = abs(number)
        f_len = len(forms)

        rule = PLURAL_RULES.get(lang)
        if rule is not None and f_len >= 3:
            return forms[min(rule(number), f_len - 1)]

        # fallback
        if f_len == 0: return ""
        if f_len == 1: return forms[0]
        return forms[0] if number == 1 else forms[1]


class LocalesController:
    def __init__(self):
        self.locale: str | None = None
        self.subs: dict[str, Callable[[], None]] = {}
        self.listeners: dict[str, list[Callable[[], None]]] = {}

    def refresh_locale(self):
        self.read_locale()
        callbacks = list(self.subs.items())
        callbacks += [(plugin_id, listener) for plugin_id, owned in list(self.listeners.items()) for listener in list(owned)]
        for plugin_id, callback in callbacks:
            try:
                callback()
            except Exception:
                logger.error(f"Locale refresh callback of '{plugin_id}' failed:", exc_info=True)

    def read_locale(self):
        self.locale = LocaleController.getInstance().getCurrentLocaleInfo().pluralLangCode

    def add_listener(self, listener: Callable[[], None], owner: str | None = None):
        owner = owner or get_plugin_id_from_stack(__id__)
        owned = self.listeners.setdefault(owner, [])
        if listener not in owned:
            owned.append(listener)
            logger.debug("Added locale listener of", owner)

    def remove_listener(self, listener: Callable[[], None], owner: str | None = None):
        owner = owner or get_plugin_id_from_stack(__id__)
        owned = self.listeners.get(owner)
        if owned and listener in owned:
            owned.remove(listener)
            if not owned:
                del self.listeners[owner]

    def subscribed_plugins(self) -> list[str]:
        return list(dict.fromkeys([*self.subs, *self.listeners]))

    def subscribe_to_refresh(self, sub: Callable[[], None]):
        plugin_id = get_plugin_id_from_stack(__id__)
        self.subs[plugin_id] = sub
        logger.debug("Subscribed to locale refresh:", plugin_id)

    def unsubscribe_from_refresh(self, plugin_id: str | None = None):
        plugin_id = plugin_id or get_plugin_id_from_stack(__id__)
        self.subs.pop(plugin_id, None)
        self.listeners.pop(plugin_id, None)

    def get_current_locale(self) -> str:
        if not self.locale:
            self.read_locale()
        return self.locale

    def generate_locale_class(self, dictionaries: dict[str, dict[str, str]]) -> Locales:
        return Locales(dictionaries, self)


PLURAL_RULES: dict[str, Callable[[int], int]] = {
    "ru": east_slavic_plural,
    "uk": east_slavic_plural,
    "be": east_slavic_plural,
    "pl": polish_plural,
    "cs": czech_plural,
    "sk": czech_plural,
    "lt": lithuanian_plural,
}
lib_strings = {
    "en": {
        "autoupdater_header": "Auto Updater",
        "autoupdate_timeout_title": "Auto Update Timeout",
        "autoupdate_timeout_hint": "Time in seconds between update checks.",
        "enable_autoupdates_title": "Auto-updates",
        "enable_autoupdates_hint": f"Auto-updates are supported for all plugins using {LIB_NAME}.",
        "not_sufficient_zwylib_ver": "{plugin_name} needs " + LIB_NAME + " {version}+, got {cur_ver}.",
        "update_bulletin_button": "Update",
        "zwylib_disabled_one": LIB_NAME + " is disabled: {name} may not work properly.",
        "zwylib_disabled_many": LIB_NAME + " is disabled: {name} and {count} more {plugins} may not work properly.",
        "plugins_plural": ["plugin", "plugins"],
        "enable_button": "Enable",
        "debug_mode_title": "Debug Mode",
        "debug_mode_hint": "Prints some info to logs.",
        "dev_header": "Developer Stuff",
        "stub_command_message": "This command is a stub for registration of subcommand. Dont use it.",
        "copy_button": "Copy",
        "restart_to_finish_update": "Restart the app to finish updating " + LIB_NAME + ".",
        "command_execution_error": "An error occurred executing command '{cmd_name}'",
        "force_update_check": "Force Update Check",
        "au_not_initialised" : "Auto updater was not started.",
        "plugin_install_error": "An error occurred while installing plugin '{}'.",
        "likely_cmd_name_misspelling": "It seems like you have misspelled the command name.",
        "alert_done": "Done",
        "alert_cancel": "Cancel",
        "force_update_check_started": "Checking for plugin updates...",
        "prefs_manage_au_tasks": "Manage autoupdate tasks",
        "prefs_manage_au_tasks_hint": "Enable/disable autoupdates for plugins",
        "prefs_au_enabled_header": "Enabled",
        "prefs_au_disabled_header": "Disabled",
        "prefs_au_tasks_hint": "Tap to toggle plugin's autoupdate status.",
        "no_plugins_using_zwylib_autoupdater_found": f"No plugins using {LIB_NAME} autoupdater found!",
        "settings_generation_error": "An error occurred while generating settings:",
        "copy_full_traceback": "Copy full traceback",
        "timestamp_storage_wiped": "Timestamp storage has been wiped!",
        "disable_ts_check_title": "Disable timestamp check",
        "wipe_ts_storage_title": "Wipe timestamp storage",
        "settings_group_error": "Failed to build the '{name}' group, see logs.",
        "au_pill_installed_title": LIB_NAME + " updated plugins: {count}",
        "au_pill_pending_title": LIB_NAME + ": plugin updates available: {count}",
        "au_pill_more": "and {count} more",
        "au_pill_explain": "Tap to see what's new, hold for options. You can turn this off in " + LIB_NAME + " settings.",
        "au_sheet_installed_title": "Plugins updated by " + LIB_NAME,
        "au_sheet_installed_hint": LIB_NAME + " installs plugin updates automatically. Here is what changed.",
        "au_sheet_pending_title": "Plugin updates available",
        "au_sheet_pending_hint": "Choose the plugins to update.",
        "au_sheet_empty_title": "No updates yet",
        "au_sheet_empty_hint": "Updates installed by " + LIB_NAME + " will appear here.",
        "au_sheet_recent_header": "Recently updated",
        "au_sheet_update_all": "Update all",
        "au_sheet_update_selected": "Update selected",
        "au_sheet_later": "Later",
        "au_sheet_close": "Close",
        "au_updating": "Updating plugins...",
        "au_updated_ok": "Plugins updated: {count}",
        "au_updated_failed": "Not updated: {names}. " + LIB_NAME + " will download them again.",
        "au_menu_check_now": "Check now",
        "au_menu_settings": "Autoupdate settings",
        "au_menu_never": "Don't show again",
        "au_menu_snooze": "Skip these versions",
        "au_banner_off": "The banner is off. You can turn it back on in " + LIB_NAME + " settings.",
        "au_ask_title": "Ask before installing",
        "au_ask_hint": "Updates are downloaded in advance but installed only after you confirm.",
        "au_pill_setting_title": "Updates banner",
        "au_pill_setting_hint": "Show in the chat list what " + LIB_NAME + " has updated.",
        "au_updates_title": "Updates",
        "au_updates_hint": "Installed and pending plugin updates",
        "au_pill_blocked_title": LIB_NAME + ": plugins not updated: {count}",
        "au_sheet_blocked_title": "Plugins not updated",
        "au_sheet_blocked_hint": LIB_NAME + " will install these updates as soon as the reason is gone.",
        "au_sheet_blocked_header": "Not updated",
        "au_blocked_app": "Needs app version {required} or newer, you have {current}. Update the app and the plugin will update too.",
        "au_blocked_lib": "Needs " + LIB_NAME + " {required} or newer, you have {current}. The plugin will update right after " + LIB_NAME + ".",
        "au_blocked_error": "The update could not be installed. " + LIB_NAME + " will try again later.",
        "au_blocked_signature": "The update is not signed by the plugin's author, so it was not installed.",
        "au_blocked_unsigned": "The plugin's updates are not signed by its author, so they are not installed automatically. Update it by hand.",
    },
    "ru": {
        "autoupdater_header": "Автообновления",
        "autoupdate_timeout_title": "Таймаут автообновления",
        "autoupdate_timeout_hint": "Время в секундах между проверками обновлений.",
        "enable_autoupdates_title": "Автообновления",
        "enable_autoupdates_hint": f"Автообновления доступны всем плагинам, использующие {LIB_NAME}.",
        "not_sufficient_zwylib_ver": "{plugin_name} нужен " + LIB_NAME + " {version}+, текущая {cur_ver}.",
        "update_bulletin_button": "Обновить",
        "zwylib_disabled_one": LIB_NAME + " выключен: {name} может работать неправильно.",
        "zwylib_disabled_many": LIB_NAME + " выключен: {name} и ещё {count} {plugins} могут работать неправильно.",
        "plugins_plural": ["плагин", "плагина", "плагинов"],
        "enable_button": "Включить",
        "debug_mode_title": "Режим отладки",
        "debug_mode_hint": "Разрешает написывать еще больше логов.",
        "dev_header": "Для разработчиков",
        "stub_command_message": "Эта команда - заглушка для регистрации подкоманд. Не используйте ее.",
        "copy_button": "Скопировать",
        "restart_to_finish_update": "Перезапустите приложение, чтобы завершить обновление " + LIB_NAME + ".",
        "command_execution_error": "Возникла ошибка при выполнении команды '{cmd_name}'",
        "force_update_check": "Проверить наличие обновлений",
        "au_not_initialised" : "Автообновлялка не была запущена.",
        "plugin_install_error": "Произошла ошибка во время установки плагина '{}'.",
        "likely_cmd_name_misspelling": "Похоже, что вы неправильно написали название команды.",
        "alert_done": "Готово",
        "alert_cancel": "Отмена",
        "force_update_check_started": "Проверка доступных обновлений...",
        "prefs_manage_au_tasks": "Задачи автообновления",
        "prefs_manage_au_tasks_hint": "Включение/отключение автообновлений для плагинов",
        "prefs_au_enabled_header": "Активные",
        "prefs_au_disabled_header": "Выключенные",
        "prefs_au_tasks_hint": "Нажмите, чтобы изменить статус автообновления плагина.",
        "no_plugins_using_zwylib_autoupdater_found": f"Плагины, использующие автообновление {LIB_NAME}, не найдены!",
        "settings_generation_error": "Не удалось построить настройки:",
        "copy_full_traceback": "Скопировать трейсбек",
        "timestamp_storage_wiped": "Метки обновлений сброшены!",
        "disable_ts_check_title": "Отключить проверку меток",
        "wipe_ts_storage_title": "Сбросить метки обновлений",
        "settings_group_error": "Не удалось построить группу «{name}», подробности в логах.",
        "au_pill_installed_title": LIB_NAME + " обновил плагины: {count}",
        "au_pill_pending_title": LIB_NAME + ": доступны обновления плагинов: {count}",
        "au_pill_more": "и ещё {count}",
        "au_pill_explain": "Нажмите, чтобы посмотреть, что нового, удерживайте для опций. Отключить можно в настройках " + LIB_NAME + ".",
        "au_sheet_installed_title": LIB_NAME + " обновил плагины",
        "au_sheet_installed_hint": LIB_NAME + " устанавливает обновления плагинов автоматически. Вот что изменилось.",
        "au_sheet_pending_title": "Доступны обновления плагинов",
        "au_sheet_pending_hint": "Выберите плагины, которые нужно обновить.",
        "au_sheet_empty_title": "Обновлений пока не было",
        "au_sheet_empty_hint": "Здесь появятся обновления, которые установит " + LIB_NAME + ".",
        "au_sheet_recent_header": "Недавно обновлены",
        "au_sheet_update_all": "Обновить всё",
        "au_sheet_update_selected": "Обновить выбранные",
        "au_sheet_later": "Позже",
        "au_sheet_close": "Закрыть",
        "au_updating": "Обновление плагинов...",
        "au_updated_ok": "Обновлено плагинов: {count}",
        "au_updated_failed": "Не обновлены: {names}. " + LIB_NAME + " скачает их заново.",
        "au_menu_check_now": "Проверить сейчас",
        "au_menu_settings": "Настройки автообновлений",
        "au_menu_never": "Больше не показывать",
        "au_menu_snooze": "Пропустить эти версии",
        "au_banner_off": "Плашка отключена. Включить её снова можно в настройках " + LIB_NAME + ".",
        "au_ask_title": "Спрашивать перед установкой",
        "au_ask_hint": "Обновления скачиваются заранее, но ставятся только после подтверждения.",
        "au_pill_setting_title": "Плашка обновлений",
        "au_pill_setting_hint": "Показывать в списке чатов, что обновил " + LIB_NAME + ".",
        "au_updates_title": "Обновления",
        "au_updates_hint": "Установленные и ожидающие обновления плагинов",
        "au_pill_blocked_title": LIB_NAME + ": не удалось обновить плагины: {count}",
        "au_sheet_blocked_title": "Плагины не обновлены",
        "au_sheet_blocked_hint": LIB_NAME + " установит эти обновления, как только причина исчезнет.",
        "au_sheet_blocked_header": "Не обновлены",
        "au_blocked_app": "Нужна версия приложения {required} или новее, у вас {current}. Обновите приложение, и плагин тоже обновится.",
        "au_blocked_lib": "Нужен " + LIB_NAME + " {required} или новее, у вас {current}. Плагин обновится сразу после " + LIB_NAME + ".",
        "au_blocked_error": "Не удалось установить обновление. " + LIB_NAME + " попробует ещё раз позже.",
        "au_blocked_signature": "Обновление не подписано автором плагина, поэтому не установлено.",
        "au_blocked_unsigned": "Обновления плагина не подписаны автором, поэтому не ставятся автоматически. Обновите его вручную.",
    },
    "uk": {
        "autoupdater_header": "Автооновлення",
        "autoupdate_timeout_title": "Таймаут автооновлення",
        "autoupdate_timeout_hint": "Час у секундах між перевірками оновлень.",
        "enable_autoupdates_title": "Автооновлення",
        "enable_autoupdates_hint": f"Автооновлення доступні усім плагінам, що використовують {LIB_NAME}.",
        "not_sufficient_zwylib_ver": "{plugin_name} потрібен " + LIB_NAME + " {version}+, поточна {cur_ver}.",
        "update_bulletin_button": "Оновити",
        "zwylib_disabled_one": LIB_NAME + " вимкнено: {name} може працювати неправильно.",
        "zwylib_disabled_many": LIB_NAME + " вимкнено: {name} та ще {count} {plugins} можуть працювати неправильно.",
        "plugins_plural": ["плагін", "плагіни", "плагінів"],
        "enable_button": "Увімкнути",
        "debug_mode_title": "Режим налагодження",
        "debug_mode_hint": "Дозволяє написувати ще більше логів.",
        "dev_header": "Для розробників",
        "stub_command_message": "Ця команда - заглушка для реєстрації підкоманд. Не використовуйте її.",
        "copy_button": "Скопіювати",
        "restart_to_finish_update": "Перезапустіть застосунок, щоб завершити оновлення " + LIB_NAME + ".",
        "command_execution_error": "Виникла помилка під час виконання команди '{cmd_name}'",
        "force_update_check": "Перевірити наявність оновлень",
        "au_not_initialised" : "Автооновлення не були ввімкнені.",
        "plugin_install_error": "Виникла помилка під час встановлення плагіну '{}'.",
        "likely_cmd_name_misspelling": "Схоже, що ви неправильно написали назву команди.",
        "alert_done": "Готово",
        "alert_cancel": "Скасувати",
        "force_update_check_started": "Перевірка доступних оновлень...",
        "prefs_manage_au_tasks": "Задачі автооновлення",
        "prefs_manage_au_tasks_hint": "Увімкнення/вимкнення автооновлень для плагінів",
        "prefs_au_enabled_header": "Активні",
        "prefs_au_disabled_header": "Вимкнені",
        "prefs_au_tasks_hint": "Натисніть, щоб змінити статус автооновлення плагіна.",
        "no_plugins_using_zwylib_autoupdater_found": f"Плагіни, що використовують автооновлення {LIB_NAME}, не знайдені!",
        "settings_generation_error": "Не вдалося побудувати налаштування:",
        "copy_full_traceback": "Скопіювати трейсбек",
        "timestamp_storage_wiped": "Мітки оновлень скинуто!",
        "disable_ts_check_title": "Вимкнути перевірку міток",
        "wipe_ts_storage_title": "Скинути мітки оновлень",
        "settings_group_error": "Не вдалося побудувати групу «{name}», подробиці в логах.",
        "au_pill_installed_title": LIB_NAME + " оновив плагіни: {count}",
        "au_pill_pending_title": LIB_NAME + ": доступні оновлення плагінів: {count}",
        "au_pill_more": "та ще {count}",
        "au_pill_explain": "Натисніть, щоб побачити, що нового, утримуйте для опцій. Вимкнути можна в налаштуваннях " + LIB_NAME + ".",
        "au_sheet_installed_title": LIB_NAME + " оновив плагіни",
        "au_sheet_installed_hint": LIB_NAME + " встановлює оновлення плагінів автоматично. Ось що змінилося.",
        "au_sheet_pending_title": "Доступні оновлення плагінів",
        "au_sheet_pending_hint": "Оберіть плагіни, які потрібно оновити.",
        "au_sheet_empty_title": "Оновлень поки не було",
        "au_sheet_empty_hint": "Тут з'являться оновлення, які встановить " + LIB_NAME + ".",
        "au_sheet_recent_header": "Нещодавно оновлені",
        "au_sheet_update_all": "Оновити все",
        "au_sheet_update_selected": "Оновити вибрані",
        "au_sheet_later": "Пізніше",
        "au_sheet_close": "Закрити",
        "au_updating": "Оновлення плагінів...",
        "au_updated_ok": "Оновлено плагінів: {count}",
        "au_updated_failed": "Не оновлені: {names}. " + LIB_NAME + " завантажить їх знову.",
        "au_menu_check_now": "Перевірити зараз",
        "au_menu_settings": "Налаштування автооновлень",
        "au_menu_never": "Більше не показувати",
        "au_menu_snooze": "Пропустити ці версії",
        "au_banner_off": "Плашку вимкнено. Увімкнути її знову можна в налаштуваннях " + LIB_NAME + ".",
        "au_ask_title": "Питати перед встановленням",
        "au_ask_hint": "Оновлення завантажуються заздалегідь, але встановлюються лише після підтвердження.",
        "au_pill_setting_title": "Плашка оновлень",
        "au_pill_setting_hint": "Показувати у списку чатів, що оновив " + LIB_NAME + ".",
        "au_updates_title": "Оновлення",
        "au_updates_hint": "Встановлені та очікувані оновлення плагінів",
        "au_pill_blocked_title": LIB_NAME + ": не вдалося оновити плагіни: {count}",
        "au_sheet_blocked_title": "Плагіни не оновлено",
        "au_sheet_blocked_hint": LIB_NAME + " встановить ці оновлення, щойно причина зникне.",
        "au_sheet_blocked_header": "Не оновлено",
        "au_blocked_app": "Потрібна версія застосунку {required} або новіша, у вас {current}. Оновіть застосунок, і плагін теж оновиться.",
        "au_blocked_lib": "Потрібен " + LIB_NAME + " {required} або новіший, у вас {current}. Плагін оновиться одразу після " + LIB_NAME + ".",
        "au_blocked_error": "Не вдалося встановити оновлення. " + LIB_NAME + " спробує ще раз пізніше.",
        "au_blocked_signature": "Оновлення не підписане автором плагіна, тому не встановлене.",
        "au_blocked_unsigned": "Оновлення плагіна не підписані автором, тому не встановлюються автоматично. Оновіть його вручну.",
    },
}

locales_controller = LocalesController()

L = locales_controller.generate_locale_class(lib_strings)
