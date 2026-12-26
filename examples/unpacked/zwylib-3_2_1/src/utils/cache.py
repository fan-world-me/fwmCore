import copy
import json
import errno
import zlib
import shutil
import os.path
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from ..core.meta import __id__, CACHE_DIRECTORY, DATA_DIRECTORY, get_plugin_id_from_stack
from .logs import build_log


class CacheFile:
    def __init__(self, filename: str, read_on_init=True, compress=False, *, owner: str | None = None):
        check_path_component(filename, "file name")
        owner = owner or get_plugin_id_from_stack(__id__)
        check_path_component(owner, "owner")

        self.filename = filename
        self.owner = owner
        self.path = os.path.join(DATA_DIRECTORY, owner, filename)
        self.raw_content = b""
        self.compress = compress
        self.logger = cache_logger
        self.write_timer: threading.Timer | None = None
        self.write_timer_lock = threading.Lock()

        self.migrate_legacy_file()
        if read_on_init:
            self.read()

    def migrate_legacy_file(self):
        legacy_path = os.path.join(CACHE_DIRECTORY, self.filename)
        with get_path_lock(self.path):
            if not os.path.isfile(legacy_path) or os.path.exists(self.path):
                return
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                move_file(legacy_path, self.path)
                self.logger.info(f"Moved '{legacy_path}' to '{self.path}'.")
            except OSError:
                self.logger.error(f"Failed to move '{legacy_path}' to '{self.path}':", exc_info=True)

    def read(self):
        if not os.path.exists(self.path):
            self.logger.debug(f"File '{self.path}' does not exist.")
            return

        try:
            with open(self.path, "rb") as file:
                file_content = file.read()

            if not file_content:
                return

            is_zlib = (
                len(file_content) >= 2 and
                (file_content[0] & 0x0F) == 8 and
                (file_content[0] * 256 + file_content[1]) % 31 == 0
            )

            if is_zlib:
                try:
                    file_content = zlib.decompress(file_content)
                except zlib.error:
                    self.logger.error(f"Header matched in '{self.path}' but decompress failed:", exc_info=True)

            self.raw_content = file_content
        except Exception:
            self.logger.error(f"Failed to load data from '{self.path}':", exc_info=True)

    def write_later(self, delay: float = 2.0):
        with self.write_timer_lock:
            if self.write_timer is not None:
                self.write_timer.cancel()
            self.write_timer = threading.Timer(delay, self.flush)
            self.write_timer.daemon = True
            self.write_timer.start()

    def flush(self):
        with self.write_timer_lock:
            timer, self.write_timer = self.write_timer, None
        if timer is None:
            return

        timer.cancel()
        self.write()

    def write(self):
        data = self.raw_content if self.raw_content is not None else b""
        if self.compress and data:
            data = zlib.compress(data, level=6)

        tmp_path = f"{self.path}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with get_path_lock(self.path):
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(tmp_path, "wb") as file:
                    file.write(data)
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(tmp_path, self.path)
        except PermissionError:
            self.logger.error(f"Have no permissions to edit '{self.path}':", exc_info=True)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def keep_broken_file(self):
        broken_path = f"{self.path}.broken"
        try:
            os.replace(self.path, broken_path)
            self.logger.warning(f"Unreadable '{self.path}' was kept as '{broken_path}'.")
        except OSError:
            self.logger.error(f"Failed to keep unreadable '{self.path}':", exc_info=True)

    def wipe(self):
        self.raw_content = b""
        self.write()

    def delete(self):
        if not os.path.exists(self.path):
            self.logger.debug(f"File '{self.path}' does not exist.")
            return

        try:
            os.remove(self.path)
        except Exception:
            self.logger.error(f"Failed to delete '{self.path}':", exc_info=True)

    @property
    def content(self) -> bytes:
        return self.raw_content

    @content.setter
    def content(self, value: bytes):
        self.raw_content = value


class JsonCacheFile(CacheFile):
    def __init__(self, filename: str, default: Any, read_on_init=True, compress=False, *, owner: str | None = None):
        self.default = default
        self.json_content = self.get_copy_of_default()
        super().__init__(filename, read_on_init, compress, owner=owner)

    def get_copy_of_default(self) -> Any:
        return copy.deepcopy(self.default)

    def read(self):
        super().read()

        if not self.raw_content:
            self.json_content = self.get_copy_of_default()
            return

        try:
            self.json_content = json.loads(self.raw_content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.logger.error(f"Failed to load JSON from '{self.path}':", exc_info=True)
            self.keep_broken_file()
            self.json_content = self.get_copy_of_default()
        finally:
            self.raw_content = b""

    def wipe(self):
        self.json_content = self.get_copy_of_default()
        self.write()

    def write(self):
        self.raw_content = json.dumps(self.json_content, ensure_ascii=False).encode("utf-8", errors="replace")
        try:
            super().write()
        finally:
            self.raw_content = b""

    def get(self, key: str, default: Any = None) -> Any:
        return self.get_dict().get(key, default)

    def get_dict(self) -> dict:
        if not isinstance(self.json_content, dict):
            raise TypeError(f"Content of '{self.filename}' is {type(self.json_content).__name__}, not dict.")
        return self.json_content

    def set(self, key: str, value: Any, *, save=True):
        self.get_dict()[key] = value
        if save:
            self.write()

    def update(self, values: dict | None = None, *, save=True, **kwargs):
        self.get_dict().update(values or {}, **kwargs)
        if save:
            self.write()

    def pop(self, key: str, default: Any = None, *, save=True) -> Any:
        value = self.get_dict().pop(key, default)
        if save:
            self.write()
        return value

    @contextmanager
    def edit(self) -> Iterator[Any]:
        yield self.json_content
        self.write()

    @property
    def content(self) -> Any:
        return self.json_content

    @content.setter
    def content(self, value: Any):
        self.json_content = value


def check_path_component(value: str, what: str):
    if not value or value in (".", "..") or os.path.basename(value) != value:
        raise ValueError(f"Invalid cache {what}: {value!r}")


def get_path_lock(path: str) -> threading.Lock:
    with path_locks_guard:
        return path_locks.setdefault(path, threading.Lock())


def move_file(source: str, destination: str):
    try:
        os.replace(source, destination)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise

    tmp_path = f"{destination}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        shutil.copyfile(source, tmp_path)
        os.replace(tmp_path, destination)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    os.remove(source)


cache_logger = build_log(f"{__id__}.cache")
path_locks: dict[str, threading.Lock] = {}
path_locks_guard = threading.Lock()
