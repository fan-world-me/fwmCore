import re
import asyncio
import os.path
import threading

from packaging.version import Version

from client_utils import get_file_loader
from base_plugin import BasePlugin

from java import cast
from java.io import File
from java.util.concurrent import ConcurrentHashMap
from android.os import Process, SystemClock
from org.telegram.messenger import AndroidUtilities, MessageObject, R
from org.telegram.ui.Components import BulletinFactory
from com.exteragram.messenger.plugins import PluginsController, Plugin, PythonPluginsEngine

from ..autoupdate.constants import AU_CHANNEL_USERNAME, AU_CHANNEL_ID, AU_MSG_ID
from ..core.locales import L
from ..core.meta import LIB_NAME, __id__, __version__, plugins_dir, parse_metainfo
from ..ui.bulletin import bulletin
from .async_tools import safe_set_future_result
from .constants import BULLETIN_DURATION_PROLONG, PLUGIN_ENABLED_PREF_PREFIX, PYTHON_ENGINE_KEY
from .deprecation import deprecate, facade_class
from .java_utils import Callback1, PyRunnable
from .logs import logger
from .media import ensure_media_downloaded


def check_zwylib_version(version: str) -> bool:
    schedule_disabled_check()
    return Version(__version__) >= Version(version)


def show_zwylib_update_bulletin(plugin_name: str, version: str):
    bulletin.show_error_with_post_redirect(
        L.not_sufficient_zwylib_ver(plugin_name=plugin_name, version=version, cur_ver=__version__),
        L.update_bulletin_button,
        -AU_CHANNEL_ID, AU_MSG_ID, peer_username=AU_CHANNEL_USERNAME
    )


@deprecate("check_zwylib_version() and show_zwylib_update_bulletin()")
def is_zwylib_version_sufficient(plugin_name: str, version: str, notify=True) -> bool:
    is_sufficient = check_zwylib_version(version)
    if notify and not is_sufficient:
        show_zwylib_update_bulletin(plugin_name, version)
    return is_sufficient


def get_elyx_plugin_dir(plugin_id: str) -> str:
    return os.path.join(plugins_dir, "ElyxPlugins", plugin_id)


def get_legacy_plugin_path(plugin_id: str) -> str:
    return os.path.join(plugins_dir, f"{plugin_id}.py")


def get_elyx_main_path(plugin_id: str) -> str | None:
    plugin_dir = get_elyx_plugin_dir(plugin_id)
    try:
        with open(os.path.join(plugin_dir, "refmap.yml"), encoding="utf-8") as file:
            main = parse_metainfo(file.read()).get("main")
    except OSError:
        return None
    return os.path.join(plugin_dir, *main.split("/")) if main else None


def get_plugin_source_paths(plugin_id: str) -> list[str]:
    elyx_dir = get_elyx_plugin_dir(plugin_id)
    if os.path.isdir(elyx_dir):
        return [
            os.path.join(root, name)
            for root, dirs, files in os.walk(elyx_dir)
            if "__pycache__" not in root.split(os.sep)
            for name in files if name.endswith(".py")
        ]

    legacy_path = get_legacy_plugin_path(plugin_id)
    return [legacy_path] if os.path.isfile(legacy_path) else []


def read_plugin_source(plugin_id: str) -> str:
    sources = []
    for path in get_plugin_source_paths(plugin_id):
        try:
            mtime = os.path.getmtime(path)
            cached = source_cache.get(path)
            if cached is None or cached[0] != mtime:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    cached = (mtime, f.read())
                source_cache[path] = cached
            sources.append(cached[1])
        except OSError:
            logger.warning(f"Failed to read source '{path}' of '{plugin_id}':", exc_info=True)
    return "\n".join(sources)


def does_plugin_require_zwylib(plugin_id: str, allow_self=False) -> bool:
    if not allow_self and plugin_id == __id__:
        return False
    return ZWYLIB_IMPORT_RE.search(read_plugin_source(plugin_id)) is not None


def does_plugin_uses_zwylib_autoupdater(plugin_id: str) -> bool:
    if plugin_id == __id__:
        return True

    source = read_plugin_source(plugin_id)
    return ZWYLIB_IMPORT_RE.search(source) is not None and AU_CALL_RE.search(source) is not None


def is_zwylib_disabled() -> bool:
    plugin = PluginRegistry.get_plugin(__id__)
    if plugin is not None and plugin.isEnabled():
        return False
    return not PluginsController.getInstance().preferences.getBoolean(PLUGIN_ENABLED_PREF_PREFIX + __id__, False)


def format_disabled_warning(names: list[str]) -> str:
    if len(names) == 1:
        return L.zwylib_disabled_one(name=names[0])
    count = len(names) - 1
    return L.zwylib_disabled_many(name=names[0], count=count, plugins=L.pluralize(count, "plugins_plural"))


def warn_if_zwylib_disabled():
    global disabled_check_scheduled
    with disabled_check_lock:
        disabled_check_scheduled = False

    try:
        if not is_zwylib_disabled() or not (plugins := PluginRegistry.get_plugins()):
            return

        names = [
            str(plugin.getName() or plugin_id)
            for plugin_id, plugin in plugins.items()
            if plugin.isEnabled() and does_plugin_require_zwylib(plugin_id)
        ]
        if not names:
            return

        BulletinFactory.global_().createSimpleBulletin(
            R.raw.error,
            format_disabled_warning(names),
            L.enable_button,
            BULLETIN_DURATION_PROLONG,
            PyRunnable(lambda: PluginsController.getInstance().setPluginEnabled(__id__, True, None)),
        ).show()
    except Exception:
        logger.error(f"Failed to check whether {LIB_NAME} is disabled:", exc_info=True)


def schedule_disabled_check():
    global disabled_check_scheduled
    with disabled_check_lock:
        if disabled_check_scheduled:
            return
        disabled_check_scheduled = True
    AndroidUtilities.runOnUIThread(PyRunnable(warn_if_zwylib_disabled), DISABLED_CHECK_DELAY_MS)


def is_plugin_loading(plugin_id: str) -> bool:
    with loaded_or_loading_lock:
        return plugin_id in loaded_or_loading_plugins


def mark_plugin_loading(plugin_id: str, loading: bool):
    with loaded_or_loading_lock:
        if loading:
            loaded_or_loading_plugins.add(plugin_id)
        elif plugin_id != __id__:
            loaded_or_loading_plugins.discard(plugin_id)


class PluginRegistry:
    @classmethod
    def get_engine_key_for_file(cls, file_path: str) -> str | None:
        engines_map = cls.get_engines()
        file = File(file_path)
        for engine_key in engines_map.keySet().toArray():
            if engines_map.get(engine_key).isPlugin(file, None):
                return str(engine_key)
        return None

    @classmethod
    def get_engines(cls) -> ConcurrentHashMap:
        return PluginsController.getEngines()

    @classmethod
    def get_plugin_engine_key(cls, plugin_id: str) -> str | None:
        plugin = cls.get_plugin(plugin_id)
        if plugin is None:
            return None
        return str(plugin.getEngine() or PYTHON_ENGINE_KEY)

    @classmethod
    def get_plugin(cls, plugin_id: str) -> Plugin | None:
        try:
            return cls.get_plugins_hashmap().get(plugin_id)
        except Exception:
            logger.error(f"Failed to get plugin '{plugin_id}':", exc_info=True)
        return None

    @classmethod
    def get_plugins_hashmap(cls) -> ConcurrentHashMap | None:
        try:
            return PluginsController.getInstance().plugins
        except Exception:
            logger.error("Failed to get the plugins map:", exc_info=True)
        return None

    @classmethod
    def get_plugin_instance(cls, plugin_id: str) -> BasePlugin | None:
        engine = cls.get_python_engine()
        return engine.pluginInstances.get(plugin_id) if engine is not None else None

    @classmethod
    def get_python_engine(cls) -> PythonPluginsEngine:
        return cast(PythonPluginsEngine, cls.get_engines().get(PYTHON_ENGINE_KEY))

    @classmethod
    def get_plugins(cls) -> dict[str, Plugin] | None:
        try:
            plugins_hashmap = cls.get_plugins_hashmap()
            return {str(entry.getKey()): entry.getValue() for entry in plugins_hashmap.entrySet().toArray()}
        except Exception:
            logger.error("Failed to get the plugins list:", exc_info=True)
        return None

    @classmethod
    def get_plugin_path(cls, plugin_id: str) -> str:
        return get_elyx_main_path(plugin_id) or get_legacy_plugin_path(plugin_id)

    @classmethod
    def is_plugin_loaded_or_loading(cls, plugin_id: str) -> bool:
        with loaded_or_loading_lock:
            if plugin_id in loaded_or_loading_plugins:
                return True
        plugin = cls.get_plugin(plugin_id)
        return bool(plugin is not None and plugin.isEnabled())


class PluginInstaller:
    @classmethod
    async def install_plugin(cls, file_path: str, timeout: float | None = 300) -> bool:
        def install_callback(error: str | None):
            if error:
                logger.error(f"Error installing '{file_path}':", exc_info=Exception(error))
                safe_set_future_result(future, False)
            else:
                safe_set_future_result(future, True)

        loop = asyncio.get_running_loop()
        future = loop.create_future()

        logger.debug(f"Installing '{os.path.split(file_path)[1]}' plugin...")

        try:
            engine_key = PluginRegistry.get_engine_key_for_file(file_path)
            if engine_key is None:
                raise Exception("No plugin engine accepts this file.")

            engine = PluginRegistry.get_engines().get(engine_key)
            threading.Thread(
                target=engine.loadPluginFromFile,
                args=(file_path, None, Callback1(install_callback), None),
                name="ZwyPluginInstall",
                daemon=True,
            ).start()
        except Exception:
            safe_set_future_result(future, False)
            logger.error(f"Error installing '{file_path}':", exc_info=True)

        try:
            return await asyncio.wait_for(future, timeout)
        except asyncio.TimeoutError:
            logger.error(f"Installation of '{file_path}' did not finish in {timeout} seconds.")
            return False

    @classmethod
    def reload_plugin(cls, plugin_id: str):
        try:
            if PluginRegistry.get_plugin(plugin_id) is None:
                logger.warning(f"Plugin '{plugin_id}' was not found, reload skipped.")
                return

            controller = PluginsController.getInstance()

            def on_disabled(error: str | None):
                if error:
                    logger.error(f"Failed to disable '{plugin_id}' for reload: {error}")
                    return
                controller.setPluginEnabled(plugin_id, True, Callback1(on_enabled))

            def on_enabled(error: str | None):
                if error:
                    logger.error(f"Failed to enable '{plugin_id}' after reload: {error}")
                else:
                    logger.debug("Plugin was reloaded:", repr(plugin_id))

            controller.setPluginEnabled(plugin_id, False, Callback1(on_disabled))
        except Exception:
            logger.error(f"Failed to reload '{plugin_id}':", exc_info=True)

    @classmethod
    async def async_download_and_install_plugin(cls, msg_obj: MessageObject, plugin_id: str, skip_media_download=False, max_tries=3) -> bool:
        if not skip_media_download:
            media_loaded = False
            for try_num in range(1, max_tries + 1):
                logger.debug("Downloading the file of", repr(plugin_id), f"(try {try_num}/{max_tries})")
                if media_loaded := await ensure_media_downloaded(msg_obj):
                    break
                if try_num < max_tries:
                    await asyncio.sleep(DOWNLOAD_RETRY_DELAY_S * try_num)

            if not media_loaded:
                logger.warning("File was not loaded. Plugin installation aborted.")
                return False

            logger.debug("File was loaded successfully.")

        file_path = get_message_file_path(msg_obj)
        if file_path is None:
            logger.warning(f"Message with the file of '{plugin_id}' has no attachment. Plugin installation aborted.")
            return False

        if not await cls.install_plugin_update(plugin_id, file_path):
            return False

        logger.info(f"Plugin '{plugin_id}' was successfully downloaded and installed.")
        return True

    @classmethod
    async def install_plugin_update(cls, plugin_id: str, file_path: str) -> bool:
        installed_engine = PluginRegistry.get_plugin_engine_key(plugin_id)
        file_engine = PluginRegistry.get_engine_key_for_file(file_path)
        if installed_engine not in (None, PYTHON_ENGINE_KEY, file_engine):
            logger.warning(
                f"Plugin '{plugin_id}' is installed by the '{installed_engine}' engine, "
                f"but the file is for '{file_engine}'. Plugin installation aborted."
            )
            return False

        return await cls.install_plugin(file_path)


PluginUtils = facade_class("PluginUtils", {
    **{name: PluginRegistry for name in (
        "get_engines", "get_python_engine", "get_engine_key_for_file", "get_plugin_engine_key", "get_plugin",
        "get_plugin_instance", "get_plugins_hashmap", "get_plugins", "get_plugin_path", "is_plugin_loaded_or_loading",
    )},
    **{name: PluginInstaller for name in ("install_plugin", "reload_plugin", "async_download_and_install_plugin")},
})


def get_message_file_path(msg_obj: MessageObject) -> str | None:
    media = MessageObject.getMedia(msg_obj)
    attachment = (media.photo or media.document) if media is not None else None
    if attachment is None:
        return None
    return str(get_file_loader().getPathToAttach(attachment, True))


def get_app_running_ms() -> int:
    return SystemClock.elapsedRealtime() - Process.getStartElapsedRealtime()


ZWYLIB_IMPORT_RE = re.compile(r"^\s*(?:import\s+zwylib\b|from\s+zwylib(?:\.\w+)*\s+import\b)", re.MULTILINE)
AU_CALL_RE = re.compile(r"\badd_autoupdater_task\s*\(")
DOWNLOAD_RETRY_DELAY_S = 2
source_cache: dict[str, tuple[float, str]] = {}
loaded_or_loading_lock = threading.Lock()
loaded_or_loading_plugins: set[str] = {__id__}
DISABLED_CHECK_DELAY_MS = 3000
disabled_check_lock = threading.Lock()
disabled_check_scheduled = False
