import hashlib
import os
import threading

from android_utils import copy_to_clipboard, run_on_ui_thread
from base_plugin import AppEvent, BasePlugin, HookResult, HookStrategy, MenuItemData, MenuItemType
from client_utils import get_last_fragment, run_on_queue
from com.exteragram.messenger.plugins import PluginsController
from file_utils import FilesController
from org.telegram.messenger import UserConfig
from org.telegram.messenger.browser import Browser
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper
from ui.settings import Divider, Header, Input, Selector, Switch, Text

from . import api, backup, i18n, integrity, quanta, shz, sig, update
from .adblock import AdBlock, PROMO_REQUEST
from .safe import guard, reports

COMPAT = {"zwylib": "ZwyLib", "malware_blocker": "Malware Blocker", "quanta": "Quanta!"}
LINKS = {"Telegram": "https://t.me/fan_world_me", "GitHub": "https://github.com/fan-world-me"}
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
        self.integrity_ok, self.integrity_detail = integrity.verify()
        if not self.integrity_ok:
            run_on_ui_thread(lambda: BulletinHelper.show_error(
                "fwmCore: " + tr("файл изменён", "file modified") + " · " + self.integrity_detail))
            return
        self.device_key()
        self.start_adblock()
        self.add_menu()
        self.register_files()
        self.add_on_send_message_hook()
        self.setup_api()
        self.check_updates_on_start()

    def on_plugin_unload(self):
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
            try:
                FilesController.unregister(backup.EXT, self.files_secret)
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
        self.files_secret = FilesController.register(FilesController.FileInfo(
            ext=backup.EXT,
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
            if name.lower().endswith("." + backup.EXT):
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
        text = params.message.strip()
        command = str(self.get_setting("trigger_command", backup.COMMAND))
        peer = getattr(params, "peer", 0)
        if text == command or text == command + " export":
            run_on_queue(lambda: self.prepare_export(peer))
            return HookResult(strategy=HookStrategy.CANCEL)
        if text == command + " status":
            run_on_ui_thread(lambda: BulletinHelper.show_info(
                f"fwmCore · {len(backup.installed())} plugins · "
                f"{tr('реклама', 'ads')}: {'ON' if self.adblock and self.adblock.enabled() else 'OFF'} · "
                f"key {self.fingerprint(sig.AUTHOR_KEY)} · "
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
        entries = [
            (pid, f"{item['name']} · v{item['version']} · "
                  f"{'ON' if item['enabled'] else 'OFF'} · "
                  f"{item['cache'] // 1024} KB" + (" · ⚙" if item["settings"] else ""))
            for pid, item in catalog.items()
        ]
        options = [
            ("settings", tr("Настройки", "Settings"), self.get_setting("export_settings", True)),
            ("data", tr("Данные и кэш", "Data and cache"), self.get_setting("export_data", False)),
            ("state", tr("Сохранить статус ВКЛ/ВЫКЛ", "Keep enabled status"), self.get_setting("export_state", True)),
            ("sign", tr("Подписать моим ключом", "Sign with my key"), self.get_setting("sign_exports", True)),
        ]

        def confirm(selected, chosen):
            priv, _ = self.device_key()
            run_on_queue(lambda: backup.export(
                peer_id,
                selected,
                chosen.get("settings", True),
                chosen.get("data", False),
                chosen.get("state", True),
                priv=priv if chosen.get("sign", True) else None,
                key_id="fwmCore-device",
            ))

        backup.selection_dialog(
            tr("Экспорт плагинов · " + backup.COMMAND, "Export plugins · " + backup.COMMAND),
            entries,
            options,
            confirm,
        )

    @guard("export saved")
    def export_to_saved(self):
        peer = UserConfig.getInstance(UserConfig.selectedAccount).getClientUserId()
        self.prepare_export(peer)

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

    @guard("compat")
    def on_compat(self, pid, enabled):
        if enabled and not PluginsController.getInstance().plugins.containsKey(pid):
            self.set_setting(f"compat_{pid}", False, reload_settings=True)
            BulletinHelper.show_error(f"{COMPAT[pid]}: " + tr("не установлен", "not installed"))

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
        ]

    @guard("language")
    def toggle_lang(self, *_):
        i18n.toggle()
        run_on_ui_thread(self.refresh_settings)

    @guard("language")
    def on_lang(self, *_):
        run_on_ui_thread(self.refresh_settings)

    @guard("settings", list)
    def create_settings(self):
        current = "EN" if i18n.lang() == "en" else "RU"
        index = {"auto": 0, "ru": 1, "en": 2}.get(i18n.choice(), 0)
        return [
            Text(text=f"🌐 {current} / {'EN' if current == 'RU' else 'RU'}",
                 icon="msg_settings", on_click=self.toggle_lang),
            Selector(key="lang", text=tr("Язык интерфейса", "Interface language"), default=index,
                     items=["Авто / Auto", "Русский", "English"], on_change=self.on_lang),
            Header(text=tr("Реклама", "Ads")),
            Switch(key="block_ads", text=tr("Блокировать рекламу", "Block ads"), default=False, on_change=self.on_ads),
            Selector(key="ad_engine", text=tr("Движок блокировки", "Ad block engine"), default=0,
                     items=["Python (AdBlock)", "DEX (Hide Proxy Sponsor)"], on_change=lambda *_: self.on_ads(self.adblock.enabled() if self.adblock else False)),
            Header(text=tr("Команда в чате", "Chat command")),
            Input(key="trigger_command", text=tr("Команда экспорта", "Export command"), default=backup.COMMAND),
            Text(text=tr("Меню экспорта → Избранное", "Export menu → Saved Messages"), icon="msg_send", on_click=lambda *_: self.export_to_saved()),
            Switch(key="export_settings", text=tr("Экспорт настроек", "Export settings"), default=True),
            Switch(key="export_data", text=tr("Экспорт данных и кэша", "Export data and cache"), default=False),
            Switch(key="export_state", text=tr("Сохранять статус ВКЛ/ВЫКЛ", "Keep enabled status"), default=True),
            Switch(key="sign_exports", text=tr("Подписывать моим ключом", "Sign with my key"), default=True),
            Header(text=tr("Импорт", "Import")),
            Switch(key="import_settings", text=tr("Восстанавливать настройки", "Restore settings"), default=True),
            Switch(key="import_data", text=tr("Восстанавливать данные и кэш", "Restore data and cache"), default=False),
            Switch(key="restore_state", text=tr("Статус как при экспорте", "Same status as exported"), default=True,
                   on_change=lambda v: run_on_ui_thread(self.refresh_settings)),
            *([Switch(key="force_enable", text=tr("Включать принудительно", "Force enable"), default=False)] if not self.get_setting("restore_state", True) else []),
            Divider(text=tr("Открой файл .fwmCore в чате или напиши .fwmCore export", "Open a .fwmCore file in chat or send .fwmCore export")),
            Header(text=tr("Shizuku и терминал", "Shizuku and terminal")),
            Switch(key="shz_api", text=tr("API для плагинов", "API for plugins"), default=True,
                   on_change=self.on_shz_toggle),
            Text(text=tr("Терминал (rish)", "Terminal (rish)") + " · " + self.shz_summary(),
                 icon="msg_key", create_sub_fragment=self.terminal),
            Text(text=tr("Доступы API и лог", "API access and log") + f" · {len(api.grants())}",
                 icon="msg_settings", create_sub_fragment=self.api_settings),
            Text(text=tr("Статус бэкендов", "Backend status"), icon="msg_info",
                 on_click=lambda *_: self.copy(self.shz_details())),
            Header(text=tr("Целостность и обновления", "Integrity and updates")),
            Text(text=tr("Самопроверка", "Self-check") + ": " + ("OK" if self.integrity_ok else self.integrity_detail),
                 icon="msg_key", on_click=lambda *_: self.copy(integrity.summary())),
            Text(text=tr("3 адаптированных модуля", "3 adapted modules") + ": " + self.module_summary(),
                 icon="msg_info", on_click=lambda *_: self.copy(self.module_details())),
            Text(text=tr("Проверить обновления", "Check for updates"), icon="msg_info",
                 on_click=self.on_update_check),
            Switch(key="update_auto", text=tr("Автопроверка при запуске", "Auto-check on start"), default=False),
            Input(key="update_url", text=tr("URL манифеста обновлений", "Update manifest URL"), default=update.DEFAULT_URL),
            Text(text=tr("Quanta! · Permission Gate", "Quanta! · Permission Gate") + ": " + self.quanta_summary(),
                 icon="msg_settings", on_click=lambda *_: self.copy(quanta.guide())),
            Header(text=tr("Совместимость", "Compatibility")),
            *[Switch(key=f"compat_{pid}", text=name, default=False, on_change=lambda v, p=pid: self.on_compat(p, v)) for pid, name in COMPAT.items()],
            Header(text="fwmCore"),
            Text(text=tr("Ключ автора", "Author key") + ": " + self.fingerprint(sig.AUTHOR_KEY), icon="msg_key",
                 on_click=lambda *_: self.copy(sig.AUTHOR_KEY)),
            Text(text=tr("Ключ устройства", "Device key") + ": " + self.fingerprint(self.get_setting("dev_pub") or ""), icon="msg_key",
                 on_click=lambda *_: self.copy(self.get_setting("dev_pub") or "")),
            Text(text=tr("Скопировать отчёт об ошибках", "Copy error report"), icon="msg_log",
                 on_click=lambda *_: self.copy("\n".join(reports) or "OK")),
            Text(text=tr("Инфо", "Info"), icon="msg_info", create_sub_fragment=self.info),
        ]

    @guard("refresh")
    def refresh_settings(self):
        fragment = get_last_fragment()
        adapter = getattr(fragment, "adapter", None)
        if adapter:
            adapter.update(True)

    def module_summary(self):
        mods = integrity.modules()
        return f"{sum(1 for m in mods if m['ok'])}/{len(mods)}"

    def module_details(self):
        return "\n".join(
            f"{m['name']} v{m['version']} · {'OK' if m['ok'] else 'MODIFIED'} · {m['upstream']}"
            for m in integrity.modules()
        )

    def quanta_summary(self):
        info = quanta.status()
        if not info["present"]:
            return tr("не установлен", "not installed")
        if not info["master"]:
            return tr("Permission Gate выключен", "Permission Gate off")
        level = quanta.LEVELS.get(info["level"], "?")
        return f"{level} · " + (tr("все разрешения", "all granted") if info["ok"]
                                else tr("не хватает: ", "missing: ") + ", ".join(info["missing"]))

    @guard("update")
    def check_updates_on_start(self):
        if not self.get_setting("update_auto", False):
            return
        url = str(self.get_setting("update_url", update.DEFAULT_URL) or update.DEFAULT_URL)
        threading.Thread(target=lambda: self._update_check(url, silent=True), daemon=True).start()

    @guard("update check")
    def on_update_check(self, *_):
        url = str(self.get_setting("update_url", update.DEFAULT_URL) or update.DEFAULT_URL)
        BulletinHelper.show_info(tr("Проверка обновления…", "Checking update…"))
        threading.Thread(target=lambda: self._update_check(url, silent=False), daemon=True).start()

    def _update_check(self, url, silent=False):
        info, err = update.check(url)
        if err:
            if not silent:
                run_on_ui_thread(lambda: BulletinHelper.show_error("fwmCore: " + err))
            return
        if not info["newer"]:
            if not silent:
                run_on_ui_thread(lambda: BulletinHelper.show_info(
                    f"fwmCore {integrity.MANIFEST.get('version', '?')}: " + tr("актуальная версия", "up to date")))
            return
        text = f"fwmCore {info['version']}\n{info['notes']}"
        if silent:
            run_on_ui_thread(lambda: BulletinHelper.show_info(text))
        else:
            run_on_ui_thread(lambda: self.confirm_dialog(
                tr("Доступно обновление", "Update available"),
                text,
                lambda: self._update_download(info),
            ))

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
                f"fwmCore {info['version']} · SHA-256 OK\n" + info["notes"],
                lambda: update.open_install(path),
            ))
        threading.Thread(target=work, daemon=True).start()

    @guard("shz api")
    def setup_api(self):
        if self.get_setting("shz_api", True):
            api.install(self)
        else:
            api.uninstall()

    @guard("shz toggle")
    def on_shz_toggle(self, enabled):
        self.setup_api()
        run_on_ui_thread(self.refresh_settings)

    def shz_summary(self):
        info = shz.status()
        name = info["backend"]
        if name == "none":
            return tr("Shizuku не найден", "Shizuku not found")
        kind = tr("привилегированный", "privileged") if info["privileged"] else tr("без привилегий", "unprivileged")
        return f"{name} · {kind} · uid {info['uid']}"

    def shz_details(self):
        info = shz.status()
        return "\n".join(f"{key}: {'YES' if value else 'NO'}" for key, value in info.items()
                         if isinstance(value, bool))

    @guard("terminal")
    def run_terminal(self, *_):
        cmd = str(self.get_setting("shz_cmd", "") or "").strip()
        if not cmd:
            BulletinHelper.show_error(tr("Введите команду", "Enter a command"))
            return
        BulletinHelper.show_info(tr("Выполнение…", "Running…"))
        threading.Thread(target=lambda: self._terminal_exec(cmd), daemon=True).start()

    @guard("terminal exec")
    def _terminal_exec(self, cmd):
        timeout = self.get_setting("shz_timeout", shz.TIMEOUT)
        try:
            timeout = max(1, min(int(timeout), 120))
        except Exception:
            timeout = shz.TIMEOUT
        code, output = shz.run(cmd, pid=shz.SELF, timeout=timeout)
        text = f"$ {cmd}\n[{shz.last_backend} · exit {code}]\n{output[:6000]}"
        run_on_ui_thread(lambda: (self.set_setting("shz_last", text), self.refresh_settings()))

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

    @guard("terminal page", list)
    def terminal(self):
        last = str(self.get_setting("shz_last", "") or "")
        return [
            Header(text=tr("Терминал · Shizuku rish", "Terminal · Shizuku rish")),
            Divider(text=self.shz_summary()),
            Input(key="shz_cmd", text=tr("Команда", "Command"), default=""),
            Text(text=tr("▶ Выполнить", "▶ Run"), icon="msg_send", on_click=self.run_terminal),
            Text(text=tr("Скопировать вывод", "Copy output"), icon="msg_copy",
                 on_click=lambda *_: self.copy(last) if last else None),
            Text(text=tr("Очистить вывод", "Clear output"), icon="msg_delete", on_click=lambda *_: self.clear_log()),
            Divider(text=tr("Бэкенды: SDK → Java Shizuku → rish → su → sh", "Backends: SDK → Java Shizuku → rish → su → sh")),
            Header(text=tr("Вывод", "Output")),
            *([Text(text=last, icon="msg_text")] if last else []),
            *[Text(text=f"[{item['time']}] {item['pid']} · {item['backend']} · exit {item['code']}\n"
                        f"$ {item['cmd']}\n{item['output'][:900]}")
              for item in list(shz.log)[-6:]],
        ]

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
            Divider(text=f"{api.NAME} v{api.VERSION}"),
        ]

    @guard("command log", list)
    def command_log(self):
        return [
            Header(text=tr("Лог выполненных команд", "Executed command log")),
            *[Text(text=f"[{item['time']}] {item['pid']} · {item['backend']} · exit {item['code']}\n"
                        f"$ {item['cmd']}\n{item['output'][:1500]}")
              for item in reversed(list(shz.log))],
        ]
