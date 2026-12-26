from .core.meta import (
    LIB_NAME,
    __description__,
    __icon__,
    __id__,
    __version__,
    __author__,
    __min_version__,
    T,
    ASYNC_SHARED_KEY,
    plugins_dir,
    get_plugin_id_from_stack,
    CACHE_DIRECTORY,
)
from .ui.constants import (
    MATCH_PARENT,
    WRAP_CONTENT,
)
from .autoupdate.constants import (
    AU_CHANNEL_USERNAME,
    AU_CHANNEL_ID,
    AU_MSG_ID,
)
from .commands.constants import (
    DEFAULT_COMMAND_PREFIX,
    ALLOWED_ARG_TYPES,
    ALLOWED_ORIGIN,
)
from .core.companion import (
    Companion,
    companion,
)
from .utils.logs import (
    is_java_obj,
    safe_mapper,
    CustomLogger,
    build_log,
    format_exc,
    format_exc_from,
    format_exc_only,
    logger,
    cmd_logger,
    au_logger,
    req_logger,
    async_logger,
    hu_logger,
)
from .core.locales import (
    SmartString,
    Locales,
    LocalesController,
    lib_strings,
    locales_controller,
    L,
)
from .utils.async_tools import (
    AsyncMarker,
    wrap_callback_methods,
    get_async_shared_state,
    AsyncManager,
    safe_call,
    safe_func_call,
    safe_set_future_result,
    safe_set_future_exception,
    async_manager,
)
from .utils.java_utils import (
    SingletonMeta,
    Callback1,
    arraylist_to_list,
    iterable_to_arraylist,
    list_to_arraylist,
    PyRunnable,
    create_bundle,
    get_type_name,
    get_reflection_member_name,
)
from .utils.hooks import (
    Hooks,
    Reflection,
    HookError,
    HookOwnerNotFoundError,
    HookNotActiveError,
    wrap_hook_callback,
    HookUtils,
    hook_max_args_method,
)
from .utils.mirror import (
    Mirror,
    field,
    method,
    Private,
    ReflectionError,
)
from .utils.hook_registry import (
    HookCall,
    Scope,
)
from .utils.versions import (
    is_client_version_sufficient,
)
from .ui.navigation import (
    open_message,
    safe_open_message,
    PickedDialogs,
    TopicKey,
    DialogPicker,
)
from .ui.bulletin import (
    InnerBulletinHelper,
    build_bulletin_helper,
    bulletin,
)
from .prefs.entries import (
    SettingEntry,
    S,
    SettingsManager,
)
from .utils.cache import (
    CacheFile,
    JsonCacheFile,
)
from .utils.media import (
    MediaDownloadObserver,
    ensure_media_downloaded,
)
from .utils.plugin import (
    PluginRegistry,
    PluginInstaller,
    check_zwylib_version,
    show_zwylib_update_bulletin,
    is_zwylib_version_sufficient,
    does_plugin_require_zwylib,
    does_plugin_uses_zwylib_autoupdater,
    PluginUtils,
    get_app_running_ms,
    loaded_or_loading_plugins,
)
from .utils.tl_requests import (
    RequestError,
    ChatAdmin,
    process_updates,
    request_callback_factory,
    Requests,
)
from .autoupdate.tasks import (
    UpdaterTask,
    add_autoupdater_task,
    remove_autoupdater_task,
    cache_all_autoupdater_tasks,
    load_cached_autoupdater_tasks,
)
from .autoupdate.scheduler import (
    AutoUpdater,
)
from .autoupdate.config import (
    toggle_plugin_autoupdates,
    AutoUpdateConfig,
    autoupdate_config,
)
from .commands.manager import (
    CommandError,
    MissingRequiredArgumentsError,
    CannotCastError,
    WrongArgumentAmountError,
    MissingRequiredArguments,
    InvalidTypeError,
    ArgSpec,
    Command,
    InternalCmdUtils,
    Dispatcher,
    CommandManager,
    stub_command_signature,
    stub_command_args,
    command_manager,
)
from .commands.builtin import (
    CommandTestUnit,
    register_zwylib_commands,
)
from .ui.plugin_cells import (
    PluginCell,
    PluginCellSettingFactory,
    plugin_cell_setting_factory_instance,
    CELL_CACHE,
)
from .core.lifecycle import (
    perform_cleanup,
    refresh_language_hook,
    reload_plugins_require_zwylib,
)
from .prefs.page import (
    PrefsGenerator,
)
from .ui.expandable import (
    ExpandableOption,
    ExpandableSwitchDispatcher,
    ExpandableSwitchManager,
)
from .ui.uikit import (
    UI,
)
from .ui.listeners import (
    ViewClickListener,
    DialogButtonClickListener,
)
from .ui.popup import (
    PopupMenuItem,
    PopupMenuBuilder,
)
from .ui.alerts import (
    AlertButton,
    AlertDialog,
)
from .ui.input_dialogs import (
    BaseInputDialog,
    StringInputDialog,
)
from .ui.selector import (
    SelectorDialog,
)
from .ui.bottom_sheet import (
    BottomSheet,
)
from .core.context import (
    PluginContext,
    plugin_context,
    for_plugin,
)
from .utils.traces import (
    TraceCollapser,
)


__all__ = [
    "LIB_NAME",
    "__description__",
    "__icon__",
    "__id__",
    "__version__",
    "__author__",
    "__min_version__",
    "MATCH_PARENT",
    "WRAP_CONTENT",
    "DEFAULT_COMMAND_PREFIX",
    "build_log",
    "format_exc",
    "format_exc_from",
    "format_exc_only",
    "locales_controller",
    "L",
    "safe_call",
    "safe_func_call",
    "async_manager",
    "SingletonMeta",
    "Callback1",
    "arraylist_to_list",
    "iterable_to_arraylist",
    "list_to_arraylist",
    "PyRunnable",
    "create_bundle",
    "Hooks",
    "Reflection",
    "HookError",
    "HookOwnerNotFoundError",
    "HookNotActiveError",
    "Mirror",
    "field",
    "method",
    "Private",
    "ReflectionError",
    "HookCall",
    "Scope",
    "HookUtils",
    "hook_max_args_method",
    "is_client_version_sufficient",
    "open_message",
    "safe_open_message",
    "PickedDialogs",
    "DialogPicker",
    "build_bulletin_helper",
    "SettingEntry",
    "S",
    "SettingsManager",
    "CacheFile",
    "JsonCacheFile",
    "ensure_media_downloaded",
    "PluginRegistry",
    "PluginInstaller",
    "check_zwylib_version",
    "show_zwylib_update_bulletin",
    "is_zwylib_version_sufficient",
    "PluginUtils",
    "RequestError",
    "ChatAdmin",
    "process_updates",
    "Requests",
    "add_autoupdater_task",
    "remove_autoupdater_task",
    "toggle_plugin_autoupdates",
    "autoupdate_config",
    "CommandError",
    "MissingRequiredArgumentsError",
    "CannotCastError",
    "WrongArgumentAmountError",
    "MissingRequiredArguments",
    "InvalidTypeError",
    "Dispatcher",
    "command_manager",
    "PluginCell",
    "PluginCellSettingFactory",
    "plugin_cell_setting_factory_instance",
    "ExpandableOption",
    "ExpandableSwitchDispatcher",
    "ExpandableSwitchManager",
    "UI",
    "ViewClickListener",
    "DialogButtonClickListener",
    "PopupMenuItem",
    "PopupMenuBuilder",
    "AlertButton",
    "AlertDialog",
    "BaseInputDialog",
    "StringInputDialog",
    "SelectorDialog",
    "BottomSheet",
    "PluginContext",
    "plugin_context",
    "for_plugin",
]

LEGACY_PRIVATE_NAMES = {
    "_T": "T",
    "_ASYNC_SHARED_KEY": "ASYNC_SHARED_KEY",
    "_plugins_dir": "plugins_dir",
    "_get_plugin_id_from_stack": "get_plugin_id_from_stack",
    "_CACHE_DIRECTORY": "CACHE_DIRECTORY",
    "_AU_CHANNEL_USERNAME": "AU_CHANNEL_USERNAME",
    "_AU_CHANNEL_ID": "AU_CHANNEL_ID",
    "_AU_MSG_ID": "AU_MSG_ID",
    "_ALLOWED_ARG_TYPES": "ALLOWED_ARG_TYPES",
    "_ALLOWED_ORIGIN": "ALLOWED_ORIGIN",
    "_Companion": "Companion",
    "_companion": "companion",
    "_is_java_obj": "is_java_obj",
    "_safe_mapper": "safe_mapper",
    "_CustomLogger": "CustomLogger",
    "_logger": "logger",
    "_cmd_logger": "cmd_logger",
    "_au_logger": "au_logger",
    "_req_logger": "req_logger",
    "_async_logger": "async_logger",
    "_hu_logger": "hu_logger",
    "_SmartString": "SmartString",
    "_Locales": "Locales",
    "_LocalesController": "LocalesController",
    "_locales": "lib_strings",
    "_AsyncMarker": "AsyncMarker",
    "_wrap_callback_methods": "wrap_callback_methods",
    "_get_async_shared_state": "get_async_shared_state",
    "_AsyncManager": "AsyncManager",
    "_safe_set_future_result": "safe_set_future_result",
    "_safe_set_future_exception": "safe_set_future_exception",
    "_get_type_name": "get_type_name",
    "_get_reflection_member_name": "get_reflection_member_name",
    "_wrap_hook_callback": "wrap_hook_callback",
    "_TopicKey": "TopicKey",
    "_InnerBulletinHelper": "InnerBulletinHelper",
    "_bulletin": "bulletin",
    "_MediaDownloadObserver": "MediaDownloadObserver",
    "_does_plugin_require_zwylib": "does_plugin_require_zwylib",
    "_does_plugin_uses_zwylib_autoupdater": "does_plugin_uses_zwylib_autoupdater",
    "_get_app_running_ms": "get_app_running_ms",
    "_loaded_or_loading_plugins": "loaded_or_loading_plugins",
    "_request_callback_factory": "request_callback_factory",
    "_UpdaterTask": "UpdaterTask",
    "_AutoUpdater": "AutoUpdater",
    "_cache_all_autoupdater_tasks": "cache_all_autoupdater_tasks",
    "_load_cached_autoupdater_tasks": "load_cached_autoupdater_tasks",
    "_AutoUpdateConfig": "AutoUpdateConfig",
    "_ArgSpec": "ArgSpec",
    "_Command": "Command",
    "_InternalCmdUtils": "InternalCmdUtils",
    "_CommandManager": "CommandManager",
    "_stub_command_signature": "stub_command_signature",
    "_stub_command_args": "stub_command_args",
    "_CommandTestUnit": "CommandTestUnit",
    "_register_zwylib_commands": "register_zwylib_commands",
    "_CELL_CACHE": "CELL_CACHE",
    "_perform_cleanup": "perform_cleanup",
    "_refresh_language_hook": "refresh_language_hook",
    "_reload_plugins_require_zwylib": "reload_plugins_require_zwylib",
    "_PrefsGenerator": "PrefsGenerator",
    "_TraceCollapser": "TraceCollapser",
}
