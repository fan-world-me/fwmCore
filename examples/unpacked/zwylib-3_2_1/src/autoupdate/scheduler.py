import re
import asyncio
import contextvars
from concurrent.futures import Future

from client_utils import run_on_queue

from ..core.meta import __id__
from ..core import state
from ..prefs.entries import S
from ..utils.async_tools import async_manager
from ..utils.logs import au_logger
from ..utils.plugin import PluginRegistry
from .checker import check_task, drop_stale_pending
from .config import autoupdate_config
from .constants import AU_CHANNEL_ID, AU_MSG_ID
from .tasks import UpdaterTask, add_autoupdater_task, cache_all_autoupdater_tasks, has_autoupdater_task, load_cached_autoupdater_tasks


def start_autoupdater():
    if state.autoupdater is None:
        state.autoupdater = AutoUpdater()
        load_cached_autoupdater_tasks()
        au_logger.debug("Added tasks from cache.")

    if not has_autoupdater_task(__id__):
        add_autoupdater_task(AU_CHANNEL_ID, AU_MSG_ID, plugin_id=__id__)

    state.autoupdater.run()


class AutoUpdater:
    def __init__(self):
        self.tasks: list[UpdaterTask] = []
        self.force_check_event = asyncio.Event()
        self.stop_event = asyncio.Event()
        self.current_task: Future | None = None
        self.run_planned = False
        self.missing_counts: dict[str, int] = {}

    def run(self):
        if self.run_planned or (self.current_task and not self.current_task.done()):
            au_logger.debug("AutoUpdater task already started.")
            return

        def run_internal():
            self.run_planned = False
            if not self.stop_event.is_set():
                self.current_task = contextvars.Context().run(async_manager.submit, self.run_loop())

        self.run_planned = True
        contextvars.Context().run(run_on_queue, run_internal, delay=START_DELAY_MS)
        au_logger.debug("Planned AutoUpdater run in", START_DELAY_MS, "ms.")

    async def run_loop(self):
        au_logger.debug("AutoUpdater loop started.")

        while not self.stop_event.is_set():
            try:
                try:
                    await asyncio.wait_for(self.force_check_event.wait(), timeout=get_check_interval())
                    au_logger.debug("Forced update check...")
                except asyncio.TimeoutError:
                    pass
                finally:
                    self.force_check_event.clear()

                if self.stop_event.is_set():
                    break

                await self.check_for_updates()
            except Exception:
                au_logger.error("Exception in async cycle:", exc_info=True)
                await asyncio.sleep(30)

        au_logger.debug("AutoUpdater loop stopped.")

    async def check_for_updates(self):
        au_logger.debug("Checking for updates...")
        drop_stale_pending()

        for task in list(self.tasks):
            try:
                await self.check_task(task)
            except Exception as e:
                if (flood_wait := get_flood_wait_seconds(e)) is not None:
                    au_logger.warning(f"Telegram asked to wait {flood_wait} s (FLOOD_WAIT), postponing the remaining checks.")
                    try:
                        await asyncio.wait_for(self.stop_event.wait(), timeout=min(flood_wait, MAX_FLOOD_WAIT_S))
                    except asyncio.TimeoutError:
                        pass
                    return
                au_logger.error(f"Update check of '{task.plugin_id}' failed:", exc_info=True)

    async def check_task(self, task: UpdaterTask):
        plugin = PluginRegistry.get_plugin(task.plugin_id)
        if not self.is_plugin_missing(task, plugin):
            await check_task(task, plugin)

    def is_plugin_missing(self, task: UpdaterTask, plugin) -> bool:
        if plugin is not None:
            self.missing_counts.pop(task.plugin_id, None)
            return False

        misses = self.missing_counts.get(task.plugin_id, 0) + 1
        self.missing_counts[task.plugin_id] = misses
        if misses >= MAX_MISSING_CHECKS:
            au_logger.debug(f"Plugin '{task.plugin_id}' was not found {misses} times. Task was removed.")
            self.missing_counts.pop(task.plugin_id, None)
            self.remove_task(task)
            autoupdate_config.forget(task.plugin_id)
        else:
            au_logger.debug(f"Plugin '{task.plugin_id}' was not found ({misses}/{MAX_MISSING_CHECKS}).")
        return True

    def remove_task(self, task: UpdaterTask):
        if task not in self.tasks:
            au_logger.warning(f"Task '{task.plugin_id}' is not present.")
            return
        self.tasks.remove(task)
        au_logger.debug(f"Removed task '{task.plugin_id}'")

    def stop(self):
        async_manager.loop.call_soon_threadsafe(self.stop_event.set)
        async_manager.loop.call_soon_threadsafe(self.force_check_event.set)

    def add_task(self, task: UpdaterTask):
        if task in self.tasks:
            au_logger.warning(f"Task {task.plugin_id} is already present.")
            return
        self.tasks.append(task)
        au_logger.debug(f"Added task '{task.plugin_id}'.")

    def remove_task_by_id(self, plugin_id: str):
        filtered_tasks = list(filter(lambda task: task.plugin_id != plugin_id, self.tasks))
        if len(filtered_tasks) < len(self.tasks):
            self.tasks = filtered_tasks
            au_logger.debug(f"Removed task '{plugin_id}'.")
        else:
            au_logger.warning(f"Task '{plugin_id}' is not present.")

    def force_update_check(self):
        async_manager.loop.call_soon_threadsafe(self.force_check_event.set)
        au_logger.debug("force_update_check")


def get_check_interval() -> int:
    return max(S.autoupdate_timeout.safe_get(int), MIN_CHECK_INTERVAL_S)


def get_flood_wait_seconds(error: Exception) -> int | None:
    match = FLOOD_WAIT_RE.search(str(error))
    return int(match.group(1)) if match else None


def stop_autoupdater():
    if state.autoupdater is None:
        return

    cache_all_autoupdater_tasks()
    state.autoupdater.stop()
    state.autoupdater = None
    au_logger.debug("AutoUpdater was stopped, tasks cached.")


START_DELAY_MS = 2000
MIN_CHECK_INTERVAL_S = 60
MAX_MISSING_CHECKS = 3
MAX_FLOOD_WAIT_S = 3600
FLOOD_WAIT_RE = re.compile(r"FLOOD_(?:PREMIUM_)?WAIT_(\d+)")
