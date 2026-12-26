import os.path

from ..core.meta import __id__
from ..core import state
from ..utils.logs import au_logger
from ..utils.plugin import PluginInstaller
from .config import autoupdate_config
from .history import UpdateEntry, update_history
from .signing import discard_verified_copy


async def install_pending_updates(plugin_ids: list[str]) -> list[str]:
    entries = {entry.plugin_id: entry for entry in update_history.pending()}
    failed = []
    for plugin_id in sorted(plugin_ids, key=lambda pid: pid == __id__):
        entry = entries.get(plugin_id)
        if entry is None:
            continue
        if not entry.file_path or not os.path.isfile(entry.file_path):
            au_logger.warning(f"Downloaded file of '{plugin_id}' is gone, it will be downloaded again.")
            update_history.remove_pending(plugin_id)
            autoupdate_config.reset_seen(plugin_id)
            failed.append(plugin_id)
            continue

        if await install_update(entry, lambda path=entry.file_path: PluginInstaller.install_plugin_update(plugin_id, path)):
            update_history.remove_pending(plugin_id)
        else:
            failed.append(plugin_id)

    if failed and state.autoupdater is not None:
        state.autoupdater.force_update_check()
    return failed


async def install_update(entry: UpdateEntry, install) -> bool:
    record = UpdateEntry(**{**entry.__dict__, "file_path": None, "seen": False})
    is_self = entry.plugin_id == __id__
    if is_self:
        record.unverified = True
        update_history.record_installed(record)

    try:
        installed = await install()
    finally:
        discard_verified_copy(entry.file_path)
    if not installed:
        if is_self:
            update_history.forget_installed(entry.plugin_id, entry.new_version)
        else:
            update_history.record_blocked(UpdateEntry(**{**record.__dict__, "reason": BLOCK_REASON_ERROR}))
        return False

    if not is_self:
        update_history.record_installed(record)
    return True


BLOCK_REASON_ERROR = "error"
