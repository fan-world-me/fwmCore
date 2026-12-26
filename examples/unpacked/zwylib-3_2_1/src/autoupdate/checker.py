import asyncio

from packaging.specifiers import SpecifierSet
from packaging.version import Version

from org.telegram.messenger import BuildVars, MessageObject, UserConfig
from com.exteragram.messenger.plugins import PluginsController

from ..core.meta import __id__, __version__
from ..prefs.entries import S
from ..utils.java_utils import arraylist_to_list
from ..utils.logs import au_logger
from ..utils.media import ensure_media_downloaded
from ..utils.plugin import PluginRegistry, PluginInstaller, get_message_file_path
from ..utils.tl_requests import Requests
from .config import autoupdate_config
from .files import (
    REQUIREMENT_APP, REQUIREMENT_LIB, build_changelog, clip_changelog,
    read_plugin_changelog, read_plugin_file_meta, read_plugin_requirements,
)
from .history import UpdateEntry, update_history
from .install import install_update
from .signing import check_update_signature, discard_verified_copy, save_verified_copy


async def check_task(task, plugin):
    plugin_id = task.plugin_id
    installed_version = str(plugin.getVersion() or "")
    if is_prerelease(installed_version):
        au_logger.debug(f"Version '{installed_version}' of '{plugin_id}' is a pre-release. Task was skipped.")
        return

    if not PluginRegistry.is_plugin_loaded_or_loading(plugin_id):
        au_logger.debug(f"Plugin '{plugin_id}' is disabled. Task was skipped.")
        return

    if not autoupdate_config.is_autoupdate_on(plugin_id):
        au_logger.debug(f"Autoupdates disabled for plugin '{plugin_id}'. Task was skipped.")
        return

    try:
        response = await asyncio.wait_for(
            Requests.get_message(-task.channel_id, task.message_id), timeout=REQUEST_TIMEOUT_S
        )
    except asyncio.TimeoutError:
        au_logger.warning(f"Request of message {task.message_id} in '{task.channel_id}' timed out.")
        return

    messages = arraylist_to_list(response.messages)
    if not messages:
        au_logger.warning(f"Message {task.message_id} not found in '{task.channel_id}'.")
        return

    message = messages[0]
    force = S.disable_ts_check.get()
    if not force and autoupdate_config.get_last_seen(task) == message.edit_date:
        au_logger.debug(f"Message of '{plugin_id}' has not been updated. Task was skipped.")
        return

    msg_obj = MessageObject(UserConfig.selectedAccount, message, False, False)
    try:
        downloaded = await asyncio.wait_for(ensure_media_downloaded(msg_obj), timeout=DOWNLOAD_TIMEOUT_S)
    except asyncio.TimeoutError:
        au_logger.warning(f"Download of the file of '{plugin_id}' timed out.")
        return

    if not downloaded:
        au_logger.warning(f"File of '{plugin_id}' was not downloaded.")
        return

    if not PluginsController.isPlugin(msg_obj):
        au_logger.debug(f"The document attached to task '{plugin_id}' message is not plugin. Task was skipped.")
        autoupdate_config.set_last_seen(task, message.edit_date)
        return

    file_path = get_message_file_path(msg_obj)
    file_id, file_version = read_plugin_file_meta(file_path) if file_path else (None, None)
    if file_id is not None and file_id != plugin_id:
        au_logger.warning(f"File of task '{plugin_id}' belongs to '{file_id}'. Task was skipped.")
        autoupdate_config.set_last_seen(task, message.edit_date)
        return

    if not force and is_newer(file_version, installed_version) is False:
        au_logger.debug(f"File version '{file_version}' of '{plugin_id}' is not newer than '{installed_version}'.")
        autoupdate_config.set_last_seen(task, message.edit_date)
        return

    entry = UpdateEntry(
        plugin_id=plugin_id,
        name=str(plugin.getName() or plugin_id),
        old_version=installed_version,
        new_version=str(file_version or ""),
        edit_date=message.edit_date,
    )
    with open(file_path, "rb") as file:
        data = file.read()
    if (rejection := check_update_signature(plugin_id, data)) is not None:
        au_logger.warning(f"Update of '{plugin_id}' to {file_version} was rejected: {rejection}.")
        entry.reason = rejection
        update_history.remove_pending(plugin_id)
        update_history.record_blocked(entry)
        autoupdate_config.set_last_seen(task, message.edit_date)
        return

    file_path = entry.file_path = save_verified_copy(plugin_id, file_path, data)
    entry.text = clip_changelog(build_changelog(read_plugin_changelog(file_path), installed_version, file_version), MAX_CHANGELOG_LENGTH)
    if (unmet := find_unmet_requirement(plugin_id, read_plugin_requirements(file_path))) is not None:
        entry.reason, entry.required, entry.current = unmet
        entry.file_path = None
        discard_verified_copy(file_path)
        update_history.remove_pending(plugin_id)
        update_history.record_blocked(entry)
        return
    if S.au_ask_before_install.get():
        update_history.remove_blocked(plugin_id)
        update_history.add_pending(entry)
        autoupdate_config.set_last_seen(task, message.edit_date)
        return

    au_logger.debug(f"Installing '{plugin_id}' {installed_version} -> {file_version}...")
    if await install_update(entry, lambda: PluginInstaller.install_plugin_update(plugin_id, file_path)):
        autoupdate_config.set_last_seen(task, message.edit_date)


def drop_stale_pending():
    versions = {}
    for entry in (*update_history.pending(), *update_history.blocked()):
        plugin = PluginRegistry.get_plugin(entry.plugin_id)
        versions[entry.plugin_id] = str(plugin.getVersion() or "") if plugin is not None else None
    update_history.drop_stale_pending(versions, is_newer)


def find_unmet_requirement(plugin_id: str, requirements: dict[str, str]) -> tuple[str, str, str] | None:
    app_version = str(BuildVars.BUILD_VERSION_STRING)
    if (required := requirements.get(REQUIREMENT_APP)) and not version_satisfies(app_version, required):
        return REQUIREMENT_APP, display_requirement(required), app_version
    if plugin_id != __id__ and (required := requirements.get(REQUIREMENT_LIB)) and not version_satisfies(__version__, required):
        return REQUIREMENT_LIB, display_requirement(required), __version__
    return None


def version_satisfies(current: str, requirement: str) -> bool:
    requirement = requirement.strip()
    try:
        specifier = SpecifierSet(requirement if requirement[:1] in SPECIFIER_CHARS else f">={requirement}")
        return specifier.contains(Version(current), prereleases=True)
    except Exception:
        au_logger.warning(f"Cannot compare version '{current}' with requirement '{requirement}', it is ignored.")
        return True


def display_requirement(requirement: str) -> str:
    requirement = requirement.strip()
    if requirement.startswith(">=") and "," not in requirement:
        return requirement[2:].strip()
    return requirement


def is_newer(new_version: str | None, installed_version: str | None) -> bool | None:
    new, installed = parse_version(new_version), parse_version(installed_version)
    if new is None or installed is None:
        return None
    return new > installed


def parse_version(version: str | None) -> Version | None:
    try:
        return Version(version) if version else None
    except Exception:
        return None


def is_prerelease(version: str | None) -> bool:
    parsed = parse_version(version)
    return parsed is not None and (parsed.is_prerelease or parsed.is_devrelease)


REQUEST_TIMEOUT_S = 60
DOWNLOAD_TIMEOUT_S = 300
MAX_CHANGELOG_LENGTH = 2000
SPECIFIER_CHARS = "<>=!~"
