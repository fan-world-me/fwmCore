import base64
import hashlib
import io
import json
import re
import zipfile

from . import sig

EXT = "fwmCore"
FILENAME = "plugins.fwmCore"
LIMIT = 64 * 1024 * 1024
MAX_ENTRIES = 4096
ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_\-]{1,63}")
SECRETS = ("token", "password", "secret", "auth_key", "authkey", "authorization", "session", "cookie", "api_key", "apikey", "private", "privkey", "mnemonic", "_priv", "priv_", "shz_", "shzgrant_")
DROP = object()
README = """# fwmCore backup (.fwmCore)

ZIP archive. manifest.json lists every file with its SHA-256 and an ECDSA P-256 signature.
plugins/<id>/ holds plugin sources: <id>.plugin is one Python file, otherwise it is an unpacked .elyx.
settings/<id>.b64 is base64 JSON of the plugin settings.
data/<id>.json holds optional plugin data, cache and preferences.
info.json holds plugin names, versions and enabled states.
If a file is edited its hash no longer matches, and fwmCore reports the backup as invalid.
"""


def _clean_value(value, depth=0):
    if depth > 8:
        return DROP
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            name = str(key)
            if any(word in name.lower() for word in SECRETS):
                continue
            cleaned = _clean_value(item, depth + 1)
            if cleaned is not DROP:
                result[name] = cleaned
        return result
    if isinstance(value, list):
        return [item for x in value if (item := _clean_value(x, depth + 1)) is not DROP]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return DROP


def clean(settings):
    result = {}
    for key, value in settings.items():
        name = str(key)
        if any(word in name.lower() for word in SECRETS):
            continue
        cleaned = _clean_value(value)
        if cleaned is not DROP:
            result[name] = cleaned
    return result


def safe_name(name):
    if not name or name.endswith("/") or "\x00" in name:
        return False
    if name.startswith("/") or ":" in name or "\\" in name:
        return False
    parts = name.split("/")
    return all(part and part not in (".", "..") for part in parts)


def manifest_payload(manifest):
    return sig.manifest_payload(manifest)


def build(plugins, settings=None, data=None, info=None, priv=None, key_id=None):
    files = {}
    for pid, sources in plugins.items():
        if not ID_RE.fullmatch(pid):
            continue
        for name, raw in sources.items():
            if safe_name(name):
                files[f"plugins/{pid}/{name}"] = bytes(raw)
    for pid, values in (settings or {}).items():
        if ID_RE.fullmatch(pid):
            raw = json.dumps(clean(values), ensure_ascii=False, default=str).encode("utf-8")
            files[f"settings/{pid}.b64"] = base64.b64encode(raw)
    for pid, values in (data or {}).items():
        if ID_RE.fullmatch(pid):
            raw = json.dumps(clean(values), ensure_ascii=False, default=str).encode("utf-8")
            files[f"data/{pid}.json"] = base64.b64encode(raw)
    if info:
        files["info.json"] = json.dumps(info, ensure_ascii=False, default=str).encode("utf-8")
    files["README.md"] = README.encode("utf-8")
    manifest = {"version": 2, "files": {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}}
    if priv:
        sig.sign_manifest(manifest, priv, key_id or sig.KEY_ID)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        for name, raw in files.items():
            archive.writestr(name, raw)
    return out.getvalue()


def read(path, device_pub=None, verify_all=True):
    plugins, settings, data, info = {}, {}, {}, {}
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES or sum(i.file_size for i in entries) > LIMIT:
            raise ValueError("too large")
        if sum(i.compress_size for i in entries) > LIMIT:
            raise ValueError("too large")
        manifest = json.loads(archive.read("manifest.json"))
        expected = manifest.get("files", {})
        seen = {}
        for entry in entries:
            name = entry.filename
            if name == "manifest.json" or not safe_name(name):
                continue
            raw = archive.read(name)
            seen[name] = hashlib.sha256(raw).hexdigest()
            parts = name.split("/", 2)
            if parts[0] == "plugins" and len(parts) == 3 and ID_RE.fullmatch(parts[1]):
                plugins.setdefault(parts[1], {})[parts[2]] = raw
            elif parts[0] == "settings" and len(parts) == 2 and name.endswith(".b64"):
                pid = parts[1][:-4]
                if ID_RE.fullmatch(pid):
                    settings[pid] = clean(json.loads(base64.b64decode(raw)))
            elif parts[0] == "data" and len(parts) == 2 and name.endswith(".json"):
                pid = parts[1][:-5]
                if ID_RE.fullmatch(pid):
                    data[pid] = clean(json.loads(base64.b64decode(raw)))
            elif name == "info.json":
                info = json.loads(raw)
        modified = seen != expected or not expected
        state = sig.verify_manifest(manifest, device_pub) if verify_all else "unsigned"
        if modified:
            state = "invalid"
        return plugins, settings, data, state, {"manifest": manifest, "info": info}
