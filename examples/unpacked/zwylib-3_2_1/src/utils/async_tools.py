import sys
import types
import asyncio
import threading
import concurrent.futures
from asyncio import Future
from collections import defaultdict
from typing import Callable, Any, Coroutine

from ..core.companion import companion
from ..core.meta import __id__, ASYNC_SHARED_KEY, get_plugin_id_from_stack
from .deprecation import deprecate
from .logs import logger, async_logger


class AsyncManager:
    def __init__(self):
        self.shared = get_async_shared_state()
        self.tasks: dict[str, set[asyncio.Task]] = defaultdict(set)
        self.owned_futures: dict[str, set[concurrent.futures.Future]] = defaultdict(set)
        self.futures_lock = threading.Lock()

    def start(self):
        if not self.ensure_running():
            async_logger.warning("Async thread is already started.")
            return
        async_logger.debug("Async thread has been started.")

    def ensure_running(self) -> bool:
        loop = self.loop
        with self.shared.lock:
            self.shared.stop_requested = False
            thread = self.shared.thread
            if thread is not None and thread.is_alive():
                return False

            thread = threading.Thread(target=self.run_event_loop, args=(loop,), daemon=True, name="ZwyAsyncThread")
            self.shared.thread = thread
            thread.start()
        return True

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        with self.shared.lock:
            loop = self.shared.loop
            if loop is None or loop.is_closed():
                loop = asyncio.new_event_loop()
                self.shared.loop = loop
                self.shared.thread = None
            return loop

    @property
    def thread(self) -> threading.Thread | None:
        return self.shared.thread

    def run_event_loop(self, loop: asyncio.AbstractEventLoop):
        asyncio.set_event_loop(loop)
        while True:
            loop.run_forever()
            with self.shared.lock:
                if getattr(self.shared, "stop_requested", False):
                    self.shared.stop_requested = False
                    self.shared.thread = None
                    break
        async_logger.debug("Async thread has been stopped.")

    def stop(self):
        self.call_in_loop(self.cancel_tasks)

    def call_in_loop(self, func: Callable, *args):
        if self.in_loop_thread():
            func(*args)
        else:
            self.loop.call_soon_threadsafe(func, *args)

    def in_loop_thread(self) -> bool:
        return self.shared.thread is threading.current_thread()

    def cancel_tasks(self, plugin_id: str | None = None) -> list[asyncio.Task]:
        owners = list(self.tasks) if plugin_id is None else [plugin_id]
        cancelled = []
        for owner in owners:
            for task in self.tasks.pop(owner, set()):
                task.cancel()
                cancelled.append(task)

        with self.futures_lock:
            future_owners = list(self.owned_futures) if plugin_id is None else [plugin_id]
            futures = [future for owner in future_owners for future in self.owned_futures.pop(owner, set())]
        for future in futures:
            future.cancel()

        if cancelled:
            async_logger.debug("Cancelled tasks:", len(cancelled), "owner:", plugin_id or "all")
        return cancelled

    def shutdown(self, timeout: float = 2.0):
        if not self.started:
            return

        async def stop_tasks():
            tasks = self.cancel_tasks()
            if tasks:
                await asyncio.wait(tasks, timeout=timeout)

            with self.shared.lock:
                if getattr(self.shared, "stop_requested", False):
                    asyncio.get_running_loop().stop()

        with self.shared.lock:
            self.shared.stop_requested = True
        asyncio.run_coroutine_threadsafe(stop_tasks(), self.loop)
        async_logger.debug("Async thread shutdown was requested.")

    @property
    def started(self) -> bool:
        thread = self.shared.thread
        return thread is not None and thread.is_alive()

    def submit(self, coro: Coroutine, *, owner: str | None = None) -> concurrent.futures.Future:
        return self.start_task(coro, owner or get_plugin_id_from_stack(__id__), raise_errors=True)

    def start_task(self, coro: Coroutine, plugin_id: str, raise_errors: bool) -> concurrent.futures.Future:
        if self.ensure_running():
            async_logger.debug("Async thread has been started.")

        async def task_wrapper():
            current_task = asyncio.current_task()
            self.tasks[plugin_id].add(current_task)

            try:
                return await coro
            except asyncio.CancelledError:
                async_logger.debug("Task was cancelled, owner:", plugin_id)
                raise
            except Exception:
                async_logger.error(f"Error in '{plugin_id}' task:", exc_info=True)
                if raise_errors:
                    raise
            finally:
                owned = self.tasks.get(plugin_id)
                if owned is not None:
                    owned.discard(current_task)
                    if not owned:
                        del self.tasks[plugin_id]

        future = asyncio.run_coroutine_threadsafe(task_wrapper(), self.loop)
        with self.futures_lock:
            self.owned_futures[plugin_id].add(future)
        future.add_done_callback(lambda done, owner=plugin_id: self.forget_future(owner, done))
        return future

    def forget_future(self, plugin_id: str, future: concurrent.futures.Future):
        with self.futures_lock:
            owned = self.owned_futures.get(plugin_id)
            if owned is not None:
                owned.discard(future)
                if not owned:
                    del self.owned_futures[plugin_id]

    @deprecate("async_manager.submit()", name="async_manager.run_task()")
    def run_task(self, coro: Coroutine) -> concurrent.futures.Future:
        return self.start_task(coro, get_plugin_id_from_stack(__id__), raise_errors=False)

    def cancel_all_tasks(self):
        self.cancel_all_for(get_plugin_id_from_stack(__id__))

    def cancel_all_for(self, plugin_id: str):
        self.call_in_loop(self.cancel_tasks, plugin_id)

    @staticmethod
    def as_callback(callback_obj, success, error=None):
        return AsyncMarker(callback_obj, success, error)

    @deprecate("async_manager.call_java()", name="async_manager.wrap_java_call()")
    async def wrap_java_call(self, java_method, *args, **kwargs):
        result = await self.call_java(java_method, *args, **kwargs)
        if len(result) == 1:
            return result[0]
        return result

    async def call_java(self, java_method, *args, timeout: float | None = None, **kwargs) -> tuple:
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        restore = None

        mutable_args = list(args)
        for i, arg in enumerate(mutable_args):
            if isinstance(arg, AsyncMarker):
                restore = wrap_callback_methods(arg, future)
                mutable_args[i] = arg.obj
                break

        try:
            java_method(*mutable_args, **kwargs)
        except Exception as e:
            if not future.done():
                future.set_exception(e)

        try:
            result = await asyncio.wait_for(future, timeout) if timeout is not None else await future
            return result if isinstance(result, tuple) else (result,)
        finally:
            if restore is not None:
                restore()


def get_async_shared_state():
    state = getattr(companion.module, "async_state", None)
    if state is None:
        state = sys.modules.pop(ASYNC_SHARED_KEY, None) or types.SimpleNamespace(
            loop=None, thread=None, lock=threading.Lock(), stop_requested=False
        )
        companion.module.async_state = state
    return state


class AsyncMarker:
    def __init__(self, obj, success_method: str, error_method: str | None = None):
        self.obj = obj
        self.success_method = success_method
        self.error_method = error_method


def wrap_callback_methods(marker: AsyncMarker, future: Future) -> Callable[[], None]:
    target_obj = marker.obj
    target_dict = target_obj.__dict__

    if target_dict.get(PATCHED_FLAG):
        raise RuntimeError(f"Callback object {target_obj!r} is already awaited by another wrap_java_call.")

    method_names = [name for name in (marker.success_method, marker.error_method) if name]
    saved_attrs = {name: target_dict.get(name, MISSING) for name in method_names}
    restore_lock = threading.Lock()
    restored = False

    def restore():
        nonlocal restored
        with restore_lock:
            if restored:
                return
            restored = True

        for name, value in saved_attrs.items():
            if value is MISSING:
                target_dict.pop(name, None)
            else:
                setattr(target_obj, name, value)
        target_dict.pop(PATCHED_FLAG, None)

    pure_success = getattr(target_obj, marker.success_method)

    def wrapped_success(*cb_args):
        restore()
        safe_call(pure_success, *cb_args)
        safe_set_future_result(future, cb_args)

    target_dict[PATCHED_FLAG] = True
    setattr(target_obj, marker.success_method, wrapped_success)

    if marker.error_method:
        pure_error = getattr(target_obj, marker.error_method)

        def wrapped_error(*cb_args):
            restore()
            safe_call(pure_error, *cb_args)
            safe_set_future_exception(future, Exception("Java error: " + " ".join(map(str, cb_args))))

        setattr(target_obj, marker.error_method, wrapped_error)

    return restore


def safe_call(func: Callable | None, *args, default: Any = None, **kwargs) -> Any:
    return call_guarded(func, args, kwargs, default, raise_task_errors=True)


def call_guarded(func: Callable | None, args, kwargs: dict, default: Any, raise_task_errors: bool) -> Any:
    if func is None:
        return default

    try:
        result = func(*args, **kwargs)
        if asyncio.iscoroutine(result):
            return async_manager.start_task(result, get_plugin_id_from_stack(__id__), raise_errors=raise_task_errors)
        return result
    except Exception:
        logger.error(f"Error in callback {getattr(func, '__qualname__', func)!r}:", exc_info=True)
        return default


def safe_set_future_result(future: Future, result: Any) -> None:
    settle_future(future, "set_result", result)


def settle_future(future: Future, setter_name: str, value: Any):
    if future.done():
        return

    def settle():
        if not future.done():
            getattr(future, setter_name)(value)

    try:
        loop = future.get_loop()
        if loop.is_closed():
            return

        loop.call_soon_threadsafe(settle)
    except Exception:
        async_logger.error("Failed to settle future:", exc_info=True)


def safe_set_future_exception(future: Future, exc: BaseException) -> None:
    settle_future(future, "set_exception", exc)


@deprecate("safe_call(func, *args)")
def safe_func_call(func: Callable | None, args: list[Any] | None = None) -> Any:
    return call_guarded(func, args or [], {}, None, raise_task_errors=False)


MISSING = object()
PATCHED_FLAG = "__zwy_async_patched__"
async_manager = AsyncManager()
