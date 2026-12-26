import base64

from android_utils import run_on_ui_thread
from base_plugin import AppEvent, MethodHook
from hook_utils import find_class
from java.lang import Boolean
from org.telegram.messenger import MessagesController, UserConfig, Utilities

from .safe import report
from .sponsor_dex import DEX_B64

PROMO_REQUEST = "TL_help_getPromoData"
MESSAGES = "org.telegram.messenger.MessagesController"
VIDEO = "org.telegram.messenger.video.VideoAds"
ONE_YEAR_SECONDS = 365 * 24 * 60 * 60


class ValueHook(MethodHook):
    def __init__(self, enabled, value):
        self.enabled = enabled
        self.value = value

    def before_hooked_method(self, param):
        try:
            if self.enabled() and param is not None:
                param.setResult(self.value)
        except Exception:
            report("adblock value")


class PromoNoOpHook(MethodHook):
    def __init__(self, enabled, cleanup):
        self.enabled = enabled
        self.cleanup = cleanup

    def before_hooked_method(self, param):
        if not self.enabled() or param is None:
            return
        try:
            param.setResult(None)
        except Exception:
            report("adblock promo")
            return
        controller = getattr(param, "thisObject", None)
        if controller is not None:
            self._run_stage(lambda: self.cleanup(controller))

    def _run_stage(self, fn):
        try:
            Utilities.stageQueue.postRunnable(lambda: fn())
        except Exception:
            report("adblock stage")


class VideoAdsLoadHook(MethodHook):
    def __init__(self, enabled, fields):
        self.enabled = enabled
        self.fields = fields

    def before_hooked_method(self, param):
        if not self.enabled() or param is None:
            return
        video_ads = getattr(param, "thisObject", None)
        if video_ads is not None:
            try:
                self.fields.set(video_ads, "loading", False)
                self.fields.set(video_ads, "loaded", True)
                ads = self.fields.get(video_ads, "ads")
                if ads is not None:
                    try:
                        ads.clear()
                    except Exception:
                        pass
            except Exception:
                report("adblock video fields")
        try:
            param.setResult(None)
        except Exception:
            report("adblock video")


class DexSponsor:
    def __init__(self, enabled):
        self.enabled = enabled
        self.clazz = None
        self.loader = None
        self.methods = {}

    def start(self):
        try:
            from dalvik.system import InMemoryDexClassLoader
            from java.nio import ByteBuffer
            from org.telegram.messenger import ApplicationLoader

            dex_bytes = base64.b64decode(DEX_B64)
            buffer = ByteBuffer.wrap(dex_bytes)
            parent = ApplicationLoader.applicationContext.getClassLoader()
            self.loader = InMemoryDexClassLoader(buffer, parent)
            self.clazz = self.loader.loadClass("dev.rooni.hideproxysponsor.HideProxySponsor")
            self.methods = {str(method.getName()): method for method in self.clazz.getMethods()}
            if "start" in self.methods and self.enabled():
                self.methods["start"].invoke(None)
            run_on_ui_thread(self.clean, delay=150)
            run_on_ui_thread(self.clean, delay=500)
        except Exception:
            report("sponsor dex start")

    def clean(self):
        if not self.enabled() or "cleanup" not in self.methods:
            return
        try:
            self.methods["cleanup"].invoke(None)
        except Exception:
            report("sponsor dex clean")

    def on_app_event(self, event):
        if event in (AppEvent.START, AppEvent.RESUME):
            self.clean()

    def stop(self):
        try:
            if "stop" in self.methods:
                self.methods["stop"].invoke(None)
        except Exception:
            report("sponsor dex stop")
        finally:
            self.methods = {}
            self.clazz = None
            self.loader = None


class Fields:
    def __init__(self):
        self.cache = {}

    def find(self, obj, name):
        if obj is None:
            return None
        try:
            current = obj.getClass()
        except Exception:
            return None
        while current is not None:
            try:
                key = (str(current.getName()), name)
                cached = self.cache.get(key)
                if cached is not None:
                    return cached
                field = current.getDeclaredField(name)
                if field is None:
                    raise ValueError("null field")
                field.setAccessible(True)
                self.cache[key] = field
                return field
            except Exception:
                try:
                    current = current.getSuperclass()
                except Exception:
                    current = None
        return None

    def get(self, obj, name, default=None):
        field = self.find(obj, name)
        if field is None:
            return default
        try:
            return field.get(obj)
        except Exception:
            return default

    def set(self, obj, name, value):
        field = self.find(obj, name)
        if field is None:
            return False
        try:
            kind = str(field.getType().getName())
            if kind == "int":
                field.setInt(obj, int(value))
            elif kind == "long":
                field.setLong(obj, int(value))
            elif kind == "boolean":
                field.setBoolean(obj, bool(value))
            else:
                field.set(obj, value)
            return True
        except Exception:
            return False


class AdBlock:
    def __init__(self, plugin):
        self.plugin = plugin
        self.fields = Fields()
        self.unhooks = []
        self.backend = None
        self.request_installed = False
        self.active = False

    def enabled(self):
        return bool(self.plugin.get_setting("block_ads", False))

    def start(self):
        self.stop()
        if not self.enabled():
            return
        if not self.request_installed:
            try:
                self.plugin.add_hook(PROMO_REQUEST, priority=10000)
                self.request_installed = True
            except Exception:
                report("adblock request")
        self.active = True
        self._install_method_hooks()
        self.backend = DexSponsor(self.enabled)
        self.backend.start()
        self.clean()

    def stop(self):
        if isinstance(self.backend, DexSponsor):
            self.backend.stop()
        self.backend = None
        for unhook in self.unhooks:
            try:
                self.plugin.unhook_method(unhook)
            except Exception:
                report("adblock stop")
        self.unhooks.clear()
        if self.active:
            self.active = False
            self._run_stage(self._restore_all_accounts)

    def _restore_all_accounts(self):
        try:
            count = int(UserConfig.MAX_ACCOUNT_COUNT)
        except Exception:
            count = 4
        for account in range(count):
            try:
                controller = MessagesController.getInstance(account)
                if controller is None:
                    continue
                self.fields.set(controller, "nextPromoInfoCheckTime", 0)
                for prefs in (controller.getMainSettings(), MessagesController.getGlobalMainSettings()):
                    prefs.edit().remove("nextPromoInfoCheckTime").apply()
            except Exception:
                report("adblock restore")

    def clean(self):
        if not self.enabled():
            return
        if self.backend:
            self.backend.clean()
        self._cleanup_all_accounts_soon()

    def on_app_event(self, event):
        if event in (AppEvent.START, AppEvent.RESUME):
            self.clean()

    def _install_method_hooks(self):
        promo = PromoNoOpHook(self.enabled, self._cleanup_messages_controller)
        for name in ("checkPromoInfo", "checkPromoInfoInternal"):
            for arity in (1, 0, 2):
                self._hook_method(MESSAGES, name, arity, promo)
        for arity in (2, 1):
            self._hook_method(MESSAGES, "isPromoDialog", arity, ValueHook(self.enabled, Boolean(False)))
        video_noop = ValueHook(self.enabled, None)
        self._hook_method(VIDEO, "load", 0, VideoAdsLoadHook(self.enabled, self.fields))
        self._hook_method(VIDEO, "schedule", 0, video_noop)
        self._hook_method(VIDEO, "show", 0, video_noop)
        self._hook_method(VIDEO, "isPopupShown", 0, ValueHook(self.enabled, Boolean(False)))

    def _hook_method(self, class_name, method_name, param_count, hook):
        try:
            method = self._find_method(class_name, method_name, param_count)
            if method is None:
                return
            unhook = self.plugin.hook_method(method, hook, priority=10000)
            if unhook is not None:
                self.unhooks.append(unhook)
        except Exception:
            report(f"adblock {method_name}")

    def _find_method(self, class_name, method_name, param_count):
        try:
            clazz = find_class(class_name)
        except Exception:
            report("adblock find_class")
            return None
        if clazz is None:
            return None
        candidates = [clazz]
        try:
            extra = clazz.getClass()
            if extra is not None and extra not in candidates:
                candidates.append(extra)
        except Exception:
            pass
        for candidate in candidates:
            current = candidate
            while current is not None:
                try:
                    methods = current.getDeclaredMethods()
                except Exception:
                    methods = []
                for method in methods:
                    try:
                        if method is None or str(method.getName()) != method_name:
                            continue
                        if self._array_len(method.getParameterTypes()) != param_count:
                            continue
                        method.setAccessible(True)
                        return method
                    except Exception:
                        continue
                try:
                    current = current.getSuperclass()
                except Exception:
                    current = None
        return None

    def _array_len(self, value):
        try:
            return len(value)
        except Exception:
            pass
        try:
            return int(value.length)
        except Exception:
            return -1

    def _to_int(self, value, default=0):
        if value is None:
            return default
        try:
            return int(value)
        except Exception:
            pass
        try:
            return int(value.intValue())
        except Exception:
            return default

    def _invoke_no_arg(self, obj, name):
        if obj is None:
            return None
        try:
            current = obj.getClass()
        except Exception:
            return None
        while current is not None:
            try:
                methods = current.getDeclaredMethods()
            except Exception:
                methods = []
            for method in methods:
                try:
                    if method is None or str(method.getName()) != name:
                        continue
                    if self._array_len(method.getParameterTypes()) != 0:
                        continue
                    method.setAccessible(True)
                    return method.invoke(obj)
                except Exception:
                    continue
            try:
                current = current.getSuperclass()
            except Exception:
                current = None
        return None

    def _run_stage(self, fn):
        try:
            Utilities.stageQueue.postRunnable(lambda: fn())
        except Exception:
            try:
                fn()
            except Exception:
                report("adblock stage")

    def _cleanup_all_accounts_soon(self):
        for delay in (0, 500, 2000):
            try:
                run_on_ui_thread(lambda: self._run_stage(self._cleanup_all_accounts), delay)
            except Exception:
                report("adblock cleanup schedule")

    def _cleanup_all_accounts(self):
        try:
            count = int(UserConfig.MAX_ACCOUNT_COUNT)
        except Exception:
            count = 4
        for account in range(count):
            try:
                controller = MessagesController.getInstance(account)
                if controller is not None:
                    self._cleanup_messages_controller(controller)
            except Exception:
                report("adblock cleanup account")

    def _cleanup_messages_controller(self, controller):
        if controller is None or not self.enabled():
            return
        should_remove = False
        try:
            should_remove = self.fields.get(controller, "promoDialog") is not None or bool(
                self._to_int(self.fields.get(controller, "promoDialogId"), 0)
            )
        except Exception:
            pass
        try:
            request_id = self._to_int(self.fields.get(controller, "checkingPromoInfoRequestId"), 0)
            if request_id:
                try:
                    controller.getConnectionsManager().cancelRequest(request_id, True)
                except Exception:
                    pass
            self.fields.set(controller, "checkingPromoInfoRequestId", 0)
        except Exception:
            pass
        try:
            now = int(controller.getConnectionsManager().getCurrentTime())
            next_check = now + ONE_YEAR_SECONDS
            self.fields.set(controller, "checkingPromoInfo", False)
            self.fields.set(controller, "nextPromoInfoCheckTime", next_check)
            self.fields.set(controller, "promoDialogId", 0)
            self.fields.set(controller, "promoDialogType", 0)
            self.fields.set(controller, "proxyDialogAddress", None)
            self._clear_promo_preferences(controller, next_check)
        except Exception:
            report("adblock cleanup fields")
        if should_remove:
            try:
                run_on_ui_thread(lambda: self._cleanup_promo_dialog_on_ui(controller))
            except Exception:
                report("adblock dialog schedule")

    def _cleanup_promo_dialog_on_ui(self, controller):
        if controller is None:
            return
        try:
            self._invoke_no_arg(controller, "removePromoDialog")
        except Exception:
            pass
        for name, value in (
            ("promoDialog", None),
            ("promoDialogId", 0),
            ("promoDialogType", 0),
            ("checkingPromoInfo", False),
            ("checkingPromoInfoRequestId", 0),
            ("proxyDialogAddress", None),
        ):
            self.fields.set(controller, name, value)

    def _clear_promo_preferences(self, controller, next_check):
        seen = set()
        try:
            self._clear_preferences(controller.getMainSettings(), next_check, seen)
        except Exception:
            pass
        try:
            self._clear_preferences(MessagesController.getGlobalMainSettings(), next_check, seen)
        except Exception:
            pass

    def _clear_preferences(self, preferences, next_check, seen):
        if preferences is None:
            return
        try:
            key = f"{preferences.getClass().getName()}:{preferences.hashCode()}"
        except Exception:
            key = str(id(preferences))
        if key in seen:
            return
        seen.add(key)
        try:
            editor = preferences.edit()
            editor.putLong("proxy_dialog", 0)
            editor.putInt("promo_dialog_type", 0)
            editor.putInt("nextPromoInfoCheckTime", int(next_check))
            editor.remove("proxyDialogAddress")
            try:
                editor.commit()
            except Exception:
                editor.apply()
        except Exception:
            report("adblock prefs")
