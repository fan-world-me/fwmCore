import hashlib
import os
import zipfile

from . import sig
from .integrity_data import MANIFEST
from .safe import report

SELF = "fwmCore"
SKIP = "__pycache__"
SELF_DATA = "src/integrity_data.py"
ADAPTED = ("src/adblock.py", "src/sponsor_dex.py", "src/backup.py")


def own_path():
    try:
        from com.exteragram.messenger.plugins import PluginsController
        path = PluginsController.getInstance().getPluginPath(SELF)
        if path:
            text = str(path)
            if os.path.isfile(text) or os.path.isdir(text):
                return text
    except Exception:
        report("integrity path")
    try:
        from elyx import get_environment
        assets = get_environment().get("assets")
        if assets is not None:
            root = str(assets.dir_path.parent)
            if os.path.isdir(root):
                return root
    except Exception:
        pass
    return os.path.dirname(os.path.dirname(os.path.abspath(own_path.__code__.co_filename)))


def own_hashes(path=None):
    path = path or own_path()
    result = {}
    try:
        if os.path.isfile(path) and zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    if name.endswith("/") or SKIP in name or name == SELF_DATA:
                        continue
                    result[name.replace("\\", "/")] = hashlib.sha256(archive.read(name)).hexdigest()
        elif os.path.isdir(path):
            for base, dirs, names in os.walk(path):
                dirs[:] = [d for d in dirs if d != SKIP]
                for name in names:
                    full = os.path.join(base, name)
                    rel = os.path.relpath(full, path).replace("\\", "/")
                    if rel == SELF_DATA:
                        continue
                    result[rel] = hashlib.sha256(open(full, "rb").read()).hexdigest()
    except Exception:
        report("integrity hashes")
        return {}
    return result


def verify():
    if sig.verify_manifest(MANIFEST) != "author":
        return False, "author signature invalid"
    expected = MANIFEST.get("files") or {}
    actual = own_hashes()
    if not actual:
        return False, "cannot read own files"
    changed = sorted(name for name, digest in expected.items() if actual.get(name) != digest)
    extra = sorted(name for name in actual if name not in expected)
    if changed or extra:
        return False, "modified: " + ", ".join((changed + extra)[:6])
    return True, "OK"


def modules():
    result = []
    actual = own_hashes()
    for name in ADAPTED:
        info = (MANIFEST.get("modules") or {}).get(name) or {}
        ok = bool(info.get("sha256")) and actual.get(name) == info["sha256"]
        result.append({
            "name": os.path.basename(name),
            "path": name,
            "version": info.get("version", "?"),
            "upstream": info.get("upstream", ""),
            "ok": ok,
        })
    return result


def modules_ok():
    return all(item["ok"] for item in modules())


def summary():
    ok, detail = verify()
    mods = "3/3" if modules_ok() else f"{sum(1 for m in modules() if m['ok'])}/3"
    return f"{'✓' if ok else '✗'} {detail} · adapted {mods}"
