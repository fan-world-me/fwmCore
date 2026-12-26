from dataclasses import dataclass

from typing_extensions import overload

from ..core.companion import companion
from ..core.meta import __id__, get_plugin_id_from_stack
from ..core import state
from ..utils.deprecation import deprecate
from ..utils.logs import logger


@deprecate("add_autoupdater_task(channel_id, message_id, plugin_id=...)", name="add_autoupdater_task(plugin_id, channel_id, message_id)")
def add_autoupdater_task_by_plugin_id(plugin_id: str, channel_id: int, message_id: int):
    return add_autoupdater_task(channel_id, message_id, plugin_id=plugin_id)


@overload
def add_autoupdater_task(channel_id: int, message_id: int, *, plugin_id: str | None = None):
    ...


@overload
def add_autoupdater_task(plugin_id: str, channel_id: int, message_id: int):
    ...


def add_autoupdater_task(channel_id, message_id, legacy_message_id=None, *, plugin_id: str | None = None):
    if isinstance(channel_id, str):
        return add_autoupdater_task_by_plugin_id(channel_id, message_id, legacy_message_id)

    if plugin_id is None:
        plugin_id = get_plugin_id_from_stack(__id__)

    if not is_valid_task_id(channel_id) or not is_valid_task_id(message_id) or message_id < 0:
        logger.error(f"AutoUpdater task of '{plugin_id}' has invalid ids: channel_id={channel_id!r}, message_id={message_id!r}. Task was not added.")
        return

    if (fixed_id := TASK_POST_FIXES.get((plugin_id, channel_id, message_id))) is not None:
        logger.info(f"AutoUpdater task of '{plugin_id}' points at the wrong post {message_id}, using {fixed_id}.")
        message_id = fixed_id

    task = UpdaterTask(plugin_id, channel_id, message_id)

    if state.autoupdater is None:
        companion.module.autoupdates_tasks.append(as_cached_task(task))
        logger.debug(f"Saved AutoUpdater task '{plugin_id}' to cache.")
        return

    state.autoupdater.add_task(task)
    logger.debug(f"Added '{plugin_id}' AutoUpdater task.")


def is_valid_task_id(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value != 0


@dataclass
class UpdaterTask:
    plugin_id: str
    channel_id: int
    message_id: int


def as_cached_task(task) -> tuple:
    if isinstance(task, tuple):
        return task
    return task.plugin_id, task.channel_id, task.message_id


def remove_autoupdater_task(plugin_id: str | None = None):
    if plugin_id is None:
        plugin_id = get_plugin_id_from_stack(__id__)

    if state.autoupdater is None:
        companion.module.autoupdates_tasks = [
            task for task in companion.module.autoupdates_tasks if as_cached_task(task)[0] != plugin_id
        ]
        logger.debug(f"Removed '{plugin_id}' AutoUpdater task from cache.")
        return

    state.autoupdater.remove_task_by_id(plugin_id)
    logger.debug(f"Removed '{plugin_id}' AutoUpdater task.")


def load_cached_autoupdater_tasks():
    cached_tasks = dict.fromkeys(as_cached_task(task) for task in companion.module.autoupdates_tasks)
    state.autoupdater.tasks = [UpdaterTask(*task) for task in cached_tasks]
    companion.module.autoupdates_tasks.clear()
    logger.debug("All AutoUpdater tasks have been loaded from cache.")


def has_autoupdater_task(plugin_id: str) -> bool:
    if state.autoupdater is None:
        return any(as_cached_task(task)[0] == plugin_id for task in companion.module.autoupdates_tasks)
    return any(task.plugin_id == plugin_id for task in state.autoupdater.tasks)


def cache_all_autoupdater_tasks():
    companion.module.autoupdates_tasks = [as_cached_task(task) for task in state.autoupdater.tasks]
    logger.debug("All AutoUpdater tasks have been cached.")


TASK_POST_FIXES = {
    ("material_settings_list", 2521243181, 100): 126,
}
