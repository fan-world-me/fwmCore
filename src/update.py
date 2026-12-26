import hashlib
import io
import json
import os
import re
import zipfile

from . import integrity, sig
from .safe import report

DEFAULT_URL = "https://github.com/fan-world-me/fwmCore/releases/latest/download/updates.json"
MAX_SIZE = 12 * 1024 * 1024


def version_tuple(value):
    return tuple(int(x) for x in re.findall(r"\d+", str(value))[:4])


def newer(candidate, current):
    a, b = version_tuple(candidate), version_tuple(current)
    return bool(a) and a > b


def _fetch(url, timeout):
    try:
        import requests
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.content
    except Exception:
        import urllib.request
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.read(MAX_SIZE + 1)


def check(url=DEFAULT_URL, timeout=8):
    try:
        data = json.loads(_fetch(url, timeout).decode("utf-8"))
    except Exception:
        report("update check")
        return None, "не удалось получить манифест"
    if sig.verify_manifest(data) != "author":
        return None, "подпись обновления неверна"
    upd = data.get("update") or {}
    version = str(upd.get("version") or "")
    link = str(upd.get("url") or "")
    digest = str(upd.get("sha256") or "").lower()
    if not version or not link.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", digest):
        return None, "неполный манифест обновления"
    return {
        "version": version,
        "url": link,
        "sha256": digest,
        "notes": str(upd.get("notes") or "")[:1000],
        "newer": newer(version, integrity.MANIFEST.get("version", "0")),
        "modules": upd.get("modules") or {},
    }, None


def download(link, digest, dest, timeout=60):
    try:
        try:
            import requests
            raw = bytearray()
            with requests.get(link, stream=True, timeout=timeout) as response:
                response.raise_for_status()
                for chunk in response.iter_content(65536):
                    raw.extend(chunk)
                    if len(raw) > MAX_SIZE:
                        return None, "слишком большой файл"
            data = bytes(raw)
        except ImportError:
            data = _fetch(link, timeout)
            if len(data) > MAX_SIZE:
                return None, "слишком большой файл"
        if hashlib.sha256(data).hexdigest() != digest:
            return None, "хеш файла не совпал"
        if not zipfile.is_zipfile(io.BytesIO(data)):
            return None, "не ZIP/ELYX"
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(data)
        return dest, None
    except Exception:
        report("update download")
        return None, "ошибка загрузки"


def backup_current():
    try:
        path = integrity.own_path()
        if not os.path.isfile(path):
            return None
        from file_utils import get_files_dir
        target_dir = os.path.join(get_files_dir(), "fwmCore")
        os.makedirs(target_dir, exist_ok=True)
        dest = os.path.join(target_dir, "rollback_" + str(integrity.MANIFEST.get("version", "0")) + ".elyx")
        with open(path, "rb") as src, open(dest, "wb") as out:
            out.write(src.read())
        return dest
    except Exception:
        report("update backup")
        return None


def open_install(path):
    try:
        backup_current()
        from android_utils import run_on_ui_thread
        from client_utils import get_last_fragment
        from java.io import File
        from org.telegram.messenger import AndroidUtilities

        def show():
            fragment = get_last_fragment()
            activity = fragment.getParentActivity() if fragment else None
            if activity is None:
                return
            java_file = File(str(path))
            for args in ((java_file, activity, False, 0), (java_file, activity, False), (java_file, activity)):
                try:
                    AndroidUtilities.openForView(*args)
                    return
                except Exception:
                    continue
            report("update open")

        run_on_ui_thread(show)
        return True
    except Exception:
        report("update install")
        return False
