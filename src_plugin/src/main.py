import hashlib
import os
import threading

from android_utils import copy_to_clipboard, run_on_ui_thread
from base_plugin import AppEvent, BasePlugin, HookResult, HookStrategy, MenuItemData, MenuItemType
from client_utils import get_last_fragment, run_on_queue
from com.exteragram.messenger.plugins import PluginsController
from file_utils import FilesController
from org.telegram.messenger.browser import Browser
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper
from ui.settings import Divider, Header, Selector, Switch, Text

from . import api, backup, bg, compat, crash, i18n, integrity, pyconsole, remote, shz, sig, terminal, update, zwy
from .adblock import AdBlock, PROMO_REQUEST
from .safe import guard, reports

LINKS = {"Telegram": "https://t.me/fan_world_me", "GitHub": "https://github.com/fan-world-me/fwmCore",
         "Канал · Channel": "https://t.me/fwmPlugins"}
WALLETS = {
    "TON · USDT": "UQCIJ8yQ0aRF0AMJ7eptJG6t1epxm5yq7lcS60yEFEO_OWPg",
    "TRC20 · USDT": "TLi38EsvBAGaKG6W1nt5gPhEACwA5bsWoJ",
}


def tr(ru, en):
    return i18n.tr(ru, en)


class FwmCore(BasePlugin):
    adblock = None

    def on_plugin_load(self):
        self.keep = []
        self.menu_id = None
        self.files_secret = None
        self.shz_state = None
        self.shz_checking = False
        self.integrity_ok, self.integrity_detail = integrity.verify()
        if not self.integrity_ok:
            run_on_ui_thread(lambda: BulletinHelper.show_error(
                "fwmCore: " + tr("файл изменён", "file modified") + " · " + self.integrity_detail))
            return
        self.device_key()
        pyconsole.attach(self)
        self.start_adblock()
        self.add_menu()
        self.register_files()
        self.add_on_send_message_hook()
        self.setup_api()
        crash.install()
        self.check_updates_on_start()
        self.start_channel_updates()

    def on_plugin_unload(self):
        crash.uninstall()
        remote.stop()
        bg.shutdown()
        pyconsole.reset()
        pyconsole.attach(None)
        api.uninstall()
        if self.adblock:
            self.adblock.stop()
            self.adblock = None
        if self.menu_id is not None:
            try:
                self.remove_menu_item(self.menu_id)
            except Exception:
                pass
            self.menu_id = None
        if self.files_secret:
            for ext, secret in self.files_secret.items():
                try:
                    FilesController.unregister(ext, secret)
                except Exception:
                    pass
            self.files_secret = None
        self.keep = []

    @guard("device key")
    def device_key(self):
        pub = self.get_setting("dev_pub")
        priv = sig.load_device_priv()
        if priv and pub and sig.public_key(priv) == pub:
            if self.get_setting("dev_priv"):
                self.set_setting("dev_priv", "")
            return priv, pub
        old = self.get_setting("dev_priv")
        if old:
            priv = str(old)
            pub = sig.public_key(priv)
        else:
            priv, pub = sig.generate_key()
        sig.save_device_priv(priv)
        self.set_setting("dev_priv", "")
        self.set_setting("dev_pub", pub)
        return priv, pub

    def fingerprint(self, pub):
        try:
            return hashlib.sha256(bytes.fromhex(pub)).hexdigest()[:16]
        except Exception:
            return "?"

    @guard("adblock")
    def start_adblock(self):
        self.adblock = AdBlock(self)
        self.adblock.start()

    @guard("menu")
    def add_menu(self):
        self.menu_id = self.add_menu_item(MenuItemData(
            menu_type=MenuItemType.MESSAGE_CONTEXT_MENU,
            text=tr("Импорт fwmCore", "Import fwmCore"),
            on_click=self.on_import,
        ))

    @guard("files")
    def register_files(self):
        self.files_secret = {}
        for ext in (backup.EXT, backup.EXT.lower()):
            self.files_secret[ext] = FilesController.register(FilesController.FileInfo(
                ext=ext,
                on_click=self.on_file_open,
            ))

    @guard("file open")
    def on_file_open(self, args):
        path = None
        try:
            if args.file is not None:
                path = str(args.file.getAbsolutePath())
        except Exception:
            pass
        message = getattr(args, "message", None)
        if path:
            run_on_queue(lambda: backup.open_import(
                path,
                self.get_setting("import_settings", True),
                self.get_setting("import_data", False),
                self.get_setting("restore_state", True),
                self.get_setting("force_enable", False),
                self.keep,
                self.get_setting("dev_pub"),
            ))
        elif message is not None:
            run_on_ui_thread(lambda: backup.offer_import(
                message,
                self.get_setting("import_settings", True),
                self.get_setting("import_data", False),
                self.get_setting("restore_state", True),
                self.get_setting("force_enable", False),
                self.keep,
                self.get_setting("dev_pub"),
            ))

    @guard("import")
    def on_import(self, context):
        message = context.get("message")
        if message is not None:
            name = ""
            try:
                name = str(message.getDocumentName() or "")
            except Exception:
                pass
            if name.lower().endswith(backup.COMMAND.lower()):
                run_on_ui_thread(lambda: backup.offer_import(
                    message,
                    self.get_setting("import_settings", True),
                    self.get_setting("import_data", False),
                    self.get_setting("restore_state", True),
                    self.get_setting("force_enable", False),
                    self.keep,
                    self.get_setting("dev_pub"),
                ))

    @guard("command")
    def on_send_message_hook(self, account, params):
        if not isinstance(getattr(params, "message", None), str):
            return HookResult()
        text = params.message.strip().lower()
        command = backup.COMMAND.lower()
        peer = getattr(params, "peer", 0)
        if text == command or text == command + " export":
            bg.run("export", self.prepare_export, peer)
            return HookResult(strategy=HookStrategy.CANCEL)
        if text == command + " import":
            message = self.find_import_message()
            if message is None:
                run_on_ui_thread(lambda: BulletinHelper.show_error(
                    tr("В этом чате нет файла .fwmCore", "No .fwmCore file in this chat")))
            else:
                run_on_ui_thread(lambda m=message: backup.offer_import(
                    m,
                    self.get_setting("import_settings", True),
                    self.get_setting("import_data", False),
                    self.get_setting("restore_state", True),
                    self.get_setting("force_enable", False),
                    self.keep,
                    self.get_setting("dev_pub"),
                ))
            return HookResult(strategy=HookStrategy.CANCEL)
        if text == command + " status":
            run_on_ui_thread(lambda: BulletinHelper.show_info(
                f"fwmCore · {len(backup.installed())} plugins · "
                f"{tr('реклама', 'ads')}: {'ON' if self.adblock and self.adblock.enabled() else 'OFF'} · "
                f"shz {shz.status()['backend']}"
            ))
            return HookResult(strategy=HookStrategy.CANCEL)
        return HookResult()

    @guard("export")
    def prepare_export(self, peer_id):
        catalog = backup.scan()
        if not catalog:
            BulletinHelper.show_error(tr("Плагины не найдены", "No plugins found"))
            return
        entries = [(pid, item["name"], item["version"]) for pid, item in catalog.items()]
        options = [
            ("settings", tr("Настройки", "Settings"), self.get_setting("export_settings", True)),
            ("data", tr("Данные и кэш", "Data and cache"), self.get_setting("export_data", False)),
            ("state", tr("Сохранить статус ВКЛ/ВЫКЛ", "Keep enabled status"), self.get_setting("export_state", True)),
            ]

        def work(selected, chosen):
            priv, _ = self.device_key()
            backup.export(
                peer_id,
                selected,
                chosen.get("settings", True),
                chosen.get("data", False),
                chosen.get("state", True),
                priv=priv,
                key_id="fwmCore-device",
            )

        def confirm(selected, chosen):
            bg.run("export", work, selected, chosen)

        backup.selection_dialog(
            tr("Экспорт плагинов", "Export plugins"),
            tr("Создаёт файл с текущими версиями плагинов.", "Creates a file with the current plugin versions."),
            entries,
            options,
            tr("Экспорт", "Export"),
            confirm,
        )

    @guard("import find")
    def find_import_message(self):
        try:
            fragment = get_last_fragment()
            messages = fragment.getMessages() if fragment else None
            if messages is None:
                return None
            for index in range(messages.size() - 1, -1, -1):
                message = messages.get(index)
                try:
                    name = str(message.getDocumentName() or "")
                except Exception:
                    continue
                if name.lower().endswith(backup.COMMAND.lower()):
                    return message
        except Exception:
            pass
        return None

    def pre_request_hook(self, request_name, account, request):
        if request_name == PROMO_REQUEST and self.adblock and self.adblock.enabled():
            return HookResult(strategy=HookStrategy.CANCEL)
        return HookResult()

    def on_app_event(self, event_type):
        if self.adblock:
            try:
                self.adblock.on_app_event(event_type)
            except Exception:
                pass

    @guard("adblock")
    def on_ads(self, enabled):
        if self.adblock:
            self.adblock.start() if enabled else self.adblock.stop()

    @guard("link")
    def open_link(self, url):
        Browser.openUrl(get_last_fragment().getParentActivity(), url)

    @guard("copy")
    def copy(self, text):
        copy_to_clipboard(text)

    def info(self):
        return [
            Header(text=tr("Автор: @fan_world_me · Fan Lab", "Author: @fan_world_me · Fan Lab")),
            *[Text(text=name, icon="msg_link", on_click=lambda *_, u=url: self.open_link(u)) for name, url in LINKS.items()],
            Header(text=tr("Поддержать автора", "Support the author")),
            *[Text(text=name, icon="msg_copy", on_click=lambda *_, a=address: self.copy(a)) for name, address in WALLETS.items()],
            Text(text=tr("Лицензия: PolyForm Strict + распространение", "License: PolyForm Strict + redistribution"), icon="msg_info",
                 on_click=lambda *_: self.open_link("https://github.com/fan-world-me/fwmCore/blob/master/LICENSE.md")),
            Divider(),
            Text(text=tr("Скопировать отчёт об ошибках", "Copy error report"), icon="msg_log",
                 on_click=lambda *_: self.copy("\n".join(reports) or "OK")),
        ]

    @guard("language")
    def on_lang(self, value):
        def apply():
            self.set_setting("lang", value, reload_settings=True)
            if self.menu_id is not None:
                self.remove_menu_item(self.menu_id)
            self.add_menu()
        run_on_ui_thread(apply)

    @guard("settings", list)
    def create_settings(self):
        self.probe_shizuku()
        index = {"auto": 0, "ru": 1, "en": 2}.get(i18n.choice(), 0)
        grants = api.grants()
        return [
            Selector(key="lang", text=tr("Язык", "Language"), default=index,
                     items=[tr("Как в Telegram", "Same as Telegram"), "Русский", "English"], on_change=self.on_lang),
            Switch(key="block_ads", text=tr("Блокировать рекламу", "Block ads"), default=False, on_change=self.on_ads),
            Switch(key="update_auto", text=tr("Автообновление с GitHub", "Auto-update from GitHub"), default=False,
                   on_change=self.on_auto_update),
            Header(text="Shizuku"),
            Text(text=terminal.status_text(self.shz_state), icon="msg_info", on_click=lambda *_: self.probe_shizuku(True)),
            Text(text=tr("Терминал", "Terminal"), icon="msg_log", on_click=self.open_terminal),
            *([Text(text=tr("Доступы плагинов", "Plugin access") + f" · {len(grants)}",
                    icon="msg_settings", create_sub_fragment=self.api_settings)] if grants else []),
            Text(text=tr("Документация API", "API docs"), icon="msg_info", create_sub_fragment=compat.api_doc),
            *compat.rows(),
            *([Switch(key="zwy_updates", text=tr("Обновления из канала (ZwyLib)", "Updates from the channel (ZwyLib)"),
                      default=True, on_change=self.on_zwy)] if zwy.installed() else []),
            Text(text=tr("Отчёты о крашах", "Crash reports"), icon="msg_log", on_click=crash.open_report),
            Header(text=tr("Перенос плагинов", "Plugin transfer")),
            Text(text=tr("Экспорт", "Export"), icon="msg_send", create_sub_fragment=self.export_settings),
            Text(text=tr("Импорт", "Import"), icon="msg_download", create_sub_fragment=self.import_settings),
            Divider(),
            Text(text=tr("О плагине", "About"), icon="msg_info", create_sub_fragment=self.info),
        ]

    @guard("settings", list)
    def export_settings(self):
        return [
            Switch(key="export_settings", text=tr("Настройки", "Settings"), default=True),
            Switch(key="export_data", text=tr("Данные и кэш", "Data and cache"), default=False),
            Switch(key="export_state", text=tr("Сохранять статус ВКЛ/ВЫКЛ", "Keep enabled status"), default=True),
        ]

    @guard("settings", list)
    def import_settings(self):
        return [
            Switch(key="import_settings", text=tr("Восстанавливать настройки", "Restore settings"), default=True),
            Switch(key="import_data", text=tr("Восстанавливать данные и кэш", "Restore data and cache"), default=False),
            Switch(key="restore_state", text=tr("Статус как при экспорте", "Same status as exported"), default=True,
                   on_change=lambda v: run_on_ui_thread(self.refresh_settings)),
            *([Switch(key="force_enable", text=tr("Включать принудительно", "Force enable"), default=False)]
              if not self.get_setting("restore_state", True) else []),
        ]

    @guard("shizuku probe")
    def probe_shizuku(self, force=False):
        if self.shz_checking or (self.shz_state and not force):
            return
        self.shz_checking = True

        def work():
            try:
                self.shz_state = shz.probe()
            finally:
                self.shz_checking = False
            run_on_ui_thread(self.refresh_settings)

        threading.Thread(target=work, daemon=True).start()

    @guard("terminal")
    def open_terminal(self, *_):
        try:
            timeout = max(1, min(int(self.get_setting("shz_timeout", shz.TIMEOUT)), 120))
        except Exception:
            timeout = shz.TIMEOUT
        run_on_ui_thread(lambda: terminal.show(timeout, self))

    @guard("refresh")
    def refresh_settings(self):
        rev = int(self.get_setting("ui_rev", 0) or 0)
        self.set_setting("ui_rev", rev + 1, reload_settings=True)

    @guard("update")
    def check_updates_on_start(self):
        if not self.get_setting("update_auto", False):
            return
        threading.Thread(target=self._update_check, daemon=True).start()

    def _update_check(self):
        info, err = update.check(update.DEFAULT_URL)
        if not err and info["newer"]:
            self._update_download(info)

    @guard("channel updates")
    def start_channel_updates(self):
        # ZwyLib может загрузиться позже fwmCore, поэтому с задержкой
        if self.get_setting("zwy_updates", True):
            run_on_queue(self._channel_update, delay=10000)

    @guard("channel updates")
    def _channel_update(self):
        if self.get_setting("zwy_updates", True) and backup.is_plugin_enabled("zwylib"):
            zwy.fallback()

    @guard("auto update switch")
    def on_auto_update(self, enabled):
        if enabled:
            self.check_updates_on_start()

    @guard("zwylib switch")
    def on_zwy(self, enabled):
        if enabled:
            self._channel_update()
        else:
            zwy.release()

    def _update_download(self, info):
        from file_utils import get_files_dir
        dest = os.path.join(get_files_dir(), "fwmCore", "update_" + info["version"] + ".elyx")
        def work():
            path, err = update.download(info["url"], info["sha256"], dest)
            if err:
                run_on_ui_thread(lambda: BulletinHelper.show_error("fwmCore: " + err))
                return
            run_on_ui_thread(lambda: self.confirm_dialog(
                tr("Установить обновление?", "Install update?"),
                f"fwmCore {info['version']}\n" + info["notes"],
                lambda: update.open_install(path),
            ))
        threading.Thread(target=work, daemon=True).start()

    @guard("shz api")
    def setup_api(self):
        api.install(self)

    def confirm_dialog(self, title, message, on_ok):
        def show():
            try:
                fragment = get_last_fragment()
                activity = fragment.getParentActivity() if fragment else None
                if activity is None:
                    return
                builder = AlertDialogBuilder(activity)
                builder.set_title(title)
                builder.set_message(message)
                builder.set_positive_button("OK", lambda d, w: (d.dismiss(), run_on_ui_thread(on_ok)))
                builder.set_negative_button("Cancel", lambda d, w: d.dismiss())
                builder.show()
            except Exception:
                pass
        run_on_ui_thread(show)

    @guard("revoke")
    def confirm_revoke(self, pid):
        self.confirm_dialog(
            tr("Отозвать доступ", "Revoke access"),
            tr("Отозвать доступ к Shizuku API для «%s»?", "Revoke Shizuku API access for '%s'?") % pid,
            lambda: (api.revoke(pid, refresh=False), run_on_ui_thread(self.refresh_settings)),
        )

    @guard("revoke all")
    def confirm_revoke_all(self):
        self.confirm_dialog(
            tr("Отозвать все доступы", "Revoke all access"),
            tr("Отозвать доступ к Shizuku API у всех плагинов?", "Revoke Shizuku API access for all plugins?"),
            lambda: (api.revoke_all(refresh=False), run_on_ui_thread(self.refresh_settings)),
        )

    @guard("clear log")
    def clear_log(self):
        shz.clear_log()
        self.set_setting("shz_last", "")
        run_on_ui_thread(self.refresh_settings)

    @guard("api page", list)
    def api_settings(self):
        granted = api.grants()
        return [
            Header(text=tr("Доступы к Shizuku API", "Shizuku API access")),
            Divider(text=tr("Согласие пользователя, а не защита: плагины в одном процессе",
                            "User consent, not a security boundary: plugins share one process")),
            *[Text(text=f"{pid} · {tr('Отозвать', 'Revoke')}", icon="msg_delete",
                   on_click=lambda *_, p=pid: self.confirm_revoke(p)) for pid in granted],
            *([Text(text=tr("Отозвать все", "Revoke all"), icon="msg_delete", red=True,
                    on_click=lambda *_: self.confirm_revoke_all())] if granted else []),
            *([Text(text=tr("Доступов нет", "No grants yet"), icon="msg_info")] if not granted else []),
            Header(text=tr("Лог команд", "Command log")),
            Text(text=tr("Открыть лог", "Open log"), icon="msg_log", create_sub_fragment=self.command_log),
            Text(text=tr("Скопировать лог", "Copy log"), icon="msg_copy", on_click=lambda *_: self.copy(shz.format_log())),
            Text(text=tr("Очистить лог", "Clear log"), icon="msg_delete", on_click=lambda *_: self.clear_log()),
        ]

    @guard("command log", list)
    def command_log(self):
        return [
            Header(text=tr("Лог выполненных команд", "Executed command log")),
            *[Text(text=f"[{item['time']}] {item['pid']} · {item['backend']} · exit {item['code']}\n"
                        f"$ {item['cmd']}\n{item['output'][:1500]}")
              for item in reversed(list(shz.log))],
        ]
