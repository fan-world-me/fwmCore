import ast
import base64
import io
import json
import os
import re
import zipfile

import plugin_settings
from android_utils import run_on_ui_thread
from client_utils import get_file_loader, get_last_fragment, run_on_queue, send_document
from com.exteragram.messenger.plugins import PluginsController
from file_utils import get_cache_dir, get_files_dir, get_plugins_dir
from hook_utils import find_class
from org.telegram.messenger import AndroidUtilities, ApplicationLoader, NotificationCenter, UserConfig
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper

from . import i18n, pack, sig
from .safe import guard, report

SELF = "fwmCore"
EXT = pack.EXT
FILENAME = pack.FILENAME
COMMAND = "." + EXT
MAX_FILE = 16 * 1024 * 1024
RESERVED = ("userconfing", "userconfig", "mainconfig", "emojiconfig", "themeconfig", "plugin_settings", "notifications", "tgnet", "cache4", "plugins")

try:
    from elyx import Callback
except ImportError:
    from java import dynamic_proxy
    from org.telegram.messenger import Utilities

    class Callback(dynamic_proxy(Utilities.Callback)):
        def __init__(self, callback):
            super().__init__()
            self.callback = callback

        def run(self, error):
            self.callback(error)


def toast(text):
    run_on_ui_thread(lambda: BulletinHelper.show_info(str(text)))


def error(text):
    run_on_ui_thread(lambda: BulletinHelper.show_error(str(text)))


def installed():
    try:
        return sorted(str(k) for k in PluginsController.getInstance().plugins.keySet().toArray() if str(k) != SELF)
    except Exception:
        report("installed")
        return []


def work_dir():
    path = os.path.join(get_files_dir(), SELF)
    os.makedirs(path, exist_ok=True)
    return path


def safe_join(base_dir, rel_name):
    base_real = os.path.realpath(base_dir)
    clean_name = os.path.basename(str(rel_name or "").replace("\\", "/"))
    if not clean_name or clean_name in (".", "..") or ":" in clean_name:
        return None
    target = os.path.realpath(os.path.join(base_real, clean_name))
    if not (target == base_real or target.startswith(base_real + os.sep)):
        return None
    return target


def safe_extract_zip(archive, dest_dir):
    dest_real = os.path.realpath(dest_dir)
    for member in archive.infolist():
        if member.is_dir() or member.file_size > MAX_FILE:
            continue
        norm = os.path.normpath(member.filename.replace("\\", "/")).lstrip("/\\")
        if not norm or norm.startswith("..") or os.path.isabs(norm) or ":" in norm:
            continue
        out_path = os.path.realpath(os.path.join(dest_real, norm))
        if not out_path.startswith(dest_real + os.sep):
            continue
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with archive.open(member, "r") as src_f, open(out_path, "wb") as dst_f:
            dst_f.write(src_f.read())


def parse_yaml(text):
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        if key:
            result[key] = val.strip().strip("'\"")
    return result


def read_metadata(content, is_json=False):
    try:
        data = json.loads(content) if is_json else parse_yaml(content)
    except Exception:
        return {}
    return {str(k): str(data[k]) for k in ("id", "name", "version", "icon") if data.get(k)}


def dir_metadata(folder):
    base_id = os.path.basename(folder)
    meta_path = None
    for name in ("refmap.yml", "refmap.yaml", "refmap.json"):
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    raw = f.read()
                ref = json.loads(raw) if name.endswith(".json") else parse_yaml(raw)
                rel = ref.get("metainfo", "")
                if rel:
                    cand = safe_join(folder, rel)
                    if cand and os.path.isfile(cand):
                        meta_path = cand
            except Exception:
                pass
            break
    if not meta_path:
        for name in ("metainfo.yml", "metainfo.yaml", "meta.yml", "meta.yaml", "metainfo.json", "meta.json"):
            cand = os.path.join(folder, name)
            if os.path.isfile(cand):
                meta_path = cand
                break
    meta = {}
    if meta_path:
        try:
            with open(meta_path, "r", encoding="utf-8", errors="ignore") as f:
                meta = read_metadata(f.read(), meta_path.endswith(".json"))
        except Exception:
            pass
    meta.setdefault("id", base_id)
    meta.setdefault("name", meta["id"])
    return meta


def zip_metadata(path_or_bytes):
    base_id = os.path.splitext(os.path.basename(str(path_or_bytes)))[0] if isinstance(path_or_bytes, str) else ""
    meta = {}
    try:
        with zipfile.ZipFile(path_or_bytes, "r") as archive:
            names = set(archive.namelist())
            meta_path = None
            for name in ("refmap.yml", "refmap.yaml", "refmap.json"):
                if name in names:
                    raw = archive.read(name).decode("utf-8", errors="ignore")
                    ref = json.loads(raw) if name.endswith(".json") else parse_yaml(raw)
                    rel = ref.get("metainfo", "")
                    if rel in names:
                        meta_path = rel
                    break
            if not meta_path:
                for name in ("metainfo.yml", "metainfo.yaml", "meta.yml", "meta.yaml", "metainfo.json", "meta.json"):
                    if name in names:
                        meta_path = name
                        break
            if not meta_path:
                for name in sorted(names):
                    if name.endswith(("/metainfo.yml", "/meta.yml")):
                        meta_path = name
                        break
            if meta_path:
                raw = archive.read(meta_path).decode("utf-8", errors="ignore")
                meta = read_metadata(raw, meta_path.endswith(".json"))
    except Exception:
        pass
    meta.setdefault("id", base_id)
    meta.setdefault("name", meta["id"])
    return meta


def file_metadata(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
        for line in text.splitlines():
            if line.startswith("__id__") or line.startswith("id:"):
                break
        tree = ast.parse(text)
        meta = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                key = node.targets[0].id.strip("_")
                if key in ("id", "name", "version", "icon"):
                    try:
                        meta[key] = str(ast.literal_eval(node.value))
                    except Exception:
                        pass
        return meta
    except Exception:
        return {}


def find_plugin_path(plugins_dir, pid):
    if not plugins_dir or not os.path.isdir(plugins_dir):
        return None
    candidates = [
        os.path.join(plugins_dir, f"{pid}.plugin"),
        os.path.join(plugins_dir, f"{pid}.py"),
        os.path.join(plugins_dir, f"{pid}.elyx"),
        os.path.join(plugins_dir, f"{pid}.eaf"),
        os.path.join(plugins_dir, "ElyxPlugins", pid),
        os.path.join(plugins_dir, "ElyxPlugins", "archives", f"{pid}.elyx"),
        os.path.join(plugins_dir, "ElyxPlugins", "archives", f"{pid}.eaf"),
        os.path.join(plugins_dir, pid),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    elyx_dir = os.path.join(plugins_dir, "ElyxPlugins")
    if os.path.isdir(elyx_dir):
        for name in os.listdir(elyx_dir):
            if name.lower() == pid.lower():
                path = os.path.join(elyx_dir, name)
                if os.path.isdir(path):
                    return path
        arch = os.path.join(elyx_dir, "archives")
        if os.path.isdir(arch):
            for name in os.listdir(arch):
                base, ext = os.path.splitext(name)
                if base.lower() == pid.lower() and ext.lower() in (".elyx", ".eaf"):
                    return os.path.join(arch, name)
    for name in os.listdir(plugins_dir):
        base, ext = os.path.splitext(name)
        if base.lower() == pid.lower() and (ext.lower() in (".plugin", ".py", ".elyx", ".eaf") or os.path.isdir(os.path.join(plugins_dir, name))):
            return os.path.join(plugins_dir, name)
    return None


def plugin_path(pid):
    try:
        pc = PluginsController.getInstance()
        path = pc.getPluginPath(pid)
        if path and os.path.exists(str(path)):
            return str(path)
    except Exception:
        pass
    return find_plugin_path(get_plugins_dir(), pid)


def is_plugin_enabled(pid):
    try:
        pc = PluginsController.getInstance()
        data = pc.getPlugins() if hasattr(pc, "getPlugins") else getattr(pc, "plugins", None)
        obj = data.get(pid) if data is not None else None
        if obj is not None and hasattr(obj, "isEnabled"):
            return bool(obj.isEnabled())
    except Exception:
        pass
    try:
        ctx = ApplicationLoader.applicationContext
        prefs = ctx.getSharedPreferences("plugin_settings", 0)
        key = f"plugin_enabled_{pid}"
        if prefs.contains(key):
            return bool(prefs.getBoolean(key, True))
        legacy = ctx.getSharedPreferences("plugins", 0)
        if legacy.contains(pid):
            return bool(legacy.getBoolean(pid, True))
    except Exception:
        pass
    return True


def set_plugin_enabled(pid, state):
    try:
        pc = PluginsController.getInstance()
        for method in pc.getClass().getDeclaredMethods():
            if str(method.getName()) == "setPluginEnabled":
                method.setAccessible(True)
                from java.lang import Boolean
                method.invoke(pc, pid, Boolean(bool(state)), None)
                return True
    except Exception:
        pass
    try:
        ctx = ApplicationLoader.applicationContext
        editor = ctx.getSharedPreferences("plugin_settings", 0).edit()
        editor.putBoolean(f"plugin_enabled_{pid}", bool(state))
        editor.apply()
        return True
    except Exception:
        report("plugin enabled")
        return False


def cache_size(pid):
    total = 0
    roots = [get_files_dir(), os.path.join(get_files_dir(), "datastores"), get_cache_dir()]
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        try:
            for name in os.listdir(root):
                if not (name.startswith(pid + "_") or name in (pid + ".json", pid + ".db", pid)):
                    continue
                path = os.path.join(root, name)
                if os.path.isfile(path):
                    total += os.path.getsize(path)
                elif os.path.isdir(path):
                    for folder, _, files in os.walk(path):
                        for f in files:
                            full = os.path.join(folder, f)
                            if os.path.isfile(full):
                                total += os.path.getsize(full)
        except Exception:
            pass
    return total


def settings_of(pid):
    try:
        return dict(plugin_settings.get_all_settings(pid) or {}) if plugin_settings else {}
    except Exception:
        return {}


def scan():
    result = {}
    plugins_dir = get_plugins_dir()
    try:
        pc = PluginsController.getInstance()
        data = pc.getPlugins() if hasattr(pc, "getPlugins") else getattr(pc, "plugins", None)
        if data is not None:
            it = data.entrySet().iterator()
            while it.hasNext():
                entry = it.next()
                try:
                    pid = str(entry.getKey())
                    if pid == SELF:
                        continue
                    obj = entry.getValue()
                    if obj is None:
                        continue
                    path = plugin_path(pid)
                    if not path:
                        continue
                    engine = ""
                    try:
                        engine = str(obj.getEngine() or "")
                    except Exception:
                        pass
                    is_elyx = "elyx" in engine.lower() or path.endswith((".elyx", ".eaf")) or os.path.isdir(path)
                    meta = zip_metadata(path) if path.endswith((".elyx", ".eaf")) else dir_metadata(path) if os.path.isdir(path) else file_metadata(path)
                    result[pid] = {
                        "id": pid,
                        "name": str(meta.get("name") or pid),
                        "version": str(meta.get("version") or "1.0"),
                        "enabled": bool(obj.isEnabled()) if hasattr(obj, "isEnabled") else is_plugin_enabled(pid),
                        "type": "elyx" if is_elyx else "python",
                        "path": path,
                        "settings": bool(settings_of(pid)),
                        "cache": cache_size(pid),
                    }
                except Exception:
                    report("scan entry")
    except Exception:
        report("scan controller")

    for folder, exts in ((os.path.join(plugins_dir, "ElyxPlugins"), ()), (plugins_dir, (".plugin", ".py", ".elyx", ".eaf"))):
        if not os.path.isdir(folder):
            continue
        try:
            for name in os.listdir(folder):
                if name in ("ElyxPlugins", "datastores", "archives", "__pycache__") or name.startswith((".", ".temp", "temp")):
                    continue
                path = os.path.join(folder, name)
                meta = {}
                is_elyx = True
                if os.path.isdir(path):
                    if folder == plugins_dir and not any(os.path.isfile(os.path.join(path, x)) for x in ("refmap.yml", "metainfo.yml", "meta.yml", "main.py")):
                        continue
                    meta = dir_metadata(path)
                elif os.path.isfile(path) and (not exts or name.endswith(exts)):
                    is_elyx = name.endswith((".elyx", ".eaf"))
                    meta = zip_metadata(path) if is_elyx else file_metadata(path)
                else:
                    continue
                pid = str(meta.get("id") or os.path.splitext(name)[0])
                if pid == SELF or pid in result or not pack.ID_RE.fullmatch(pid):
                    continue
                result[pid] = {
                    "id": pid,
                    "name": str(meta.get("name") or pid),
                    "version": str(meta.get("version") or "1.0"),
                    "enabled": is_plugin_enabled(pid),
                    "type": "elyx" if is_elyx else "python",
                    "path": path,
                    "settings": bool(settings_of(pid)),
                    "cache": cache_size(pid),
                }
        except Exception:
            report("scan folder")
    return dict(sorted(result.items()))


def sources(pid):
    path = plugin_path(pid)
    if not path or not os.path.exists(path):
        return {}
    found = {}
    try:
        if os.path.isdir(path):
            total = 0
            for folder, dirs, names in os.walk(path):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                for name in names:
                    full = os.path.join(folder, name)
                    if name.endswith((".pyc", ".DS_Store")) or not os.path.isfile(full):
                        continue
                    size = os.path.getsize(full)
                    if size > MAX_FILE or total + size > pack.LIMIT:
                        continue
                    with open(full, "rb") as f:
                        found[os.path.relpath(full, path).replace("\\", "/")] = f.read()
                    total += size
            return found
        if path.endswith((".elyx", ".eaf")):
            with zipfile.ZipFile(path, "r") as archive:
                for member in archive.infolist():
                    if member.is_dir() or member.file_size > MAX_FILE:
                        continue
                    name = member.filename.replace("\\", "/").lstrip("/")
                    if pack.safe_name(name) and "__pycache__" not in name and not name.endswith(".pyc"):
                        found[name] = archive.read(member)
            return found
        with open(path, "rb") as f:
            data = f.read()
        if len(data) <= MAX_FILE:
            found[pid + ".plugin"] = data
    except Exception:
        report(f"sources {pid}")
    return found


def dump_data(pid):
    data = {"datastores": {}, "files": {}, "prefs": {}}
    try:
        files_dir = str(ApplicationLoader.getFilesDirFixed().getAbsolutePath())
        ctx = ApplicationLoader.applicationContext
        ds_dir = os.path.join(files_dir, "datastores")
        if os.path.isdir(ds_dir):
            for name in os.listdir(ds_dir):
                if name.startswith(pid + "_") or name == pid + ".json":
                    full = os.path.join(ds_dir, name)
                    if os.path.isfile(full) and os.path.getsize(full) <= MAX_FILE:
                        try:
                            with open(full, "r", encoding="utf-8", errors="ignore") as f:
                                data["datastores"][name] = json.load(f)
                        except Exception:
                            pass
        if os.path.isdir(files_dir):
            for name in os.listdir(files_dir):
                if name.startswith(pid + "_") or name in (pid + ".json", pid + ".db"):
                    full = os.path.join(files_dir, name)
                    if os.path.isfile(full) and os.path.getsize(full) <= MAX_FILE:
                        try:
                            with open(full, "rb") as f:
                                data["files"][name] = base64.b64encode(f.read()).decode("utf-8")
                        except Exception:
                            pass
        for pname in (pid, pid + "_prefs", "plugin_" + pid):
            try:
                prefs = ctx.getSharedPreferences(pname, 0)
                entries = prefs.getAll()
                if entries and entries.size() > 0:
                    mapping = {}
                    it = entries.entrySet().iterator()
                    while it.hasNext():
                        entry = it.next()
                        key = str(entry.getKey())
                        if not any(word in key.lower() for word in pack.SECRETS):
                            value = entry.getValue()
                            if isinstance(value, (bool, int, float, str)):
                                mapping[key] = value
                    if mapping:
                        data["prefs"][pname] = mapping
            except Exception:
                pass
    except Exception:
        report(f"dump data {pid}")
    return data if any(data.values()) else None


def owned(pid, name, exact):
    name = str(name)
    if name.split(".")[0].lower() in RESERVED:
        return False
    return name in exact or name.startswith(pid + "_")


def restore_data(pid, data):
    if not isinstance(data, dict):
        return
    try:
        files_dir = str(ApplicationLoader.getFilesDirFixed().getAbsolutePath())
        ctx = ApplicationLoader.applicationContext
        ds_dir = os.path.join(files_dir, "datastores")
        for name, content in (data.get("datastores") or {}).items():
            try:
                path = safe_join(ds_dir, name) if owned(pid, name, (pid + ".json",)) else None
                if path:
                    os.makedirs(ds_dir, exist_ok=True)
                    with open(path, "w", encoding="utf-8") as f:
                        json.dump(content, f, ensure_ascii=False)
            except Exception:
                report("restore datastore")
        for name, encoded in (data.get("files") or {}).items():
            try:
                path = safe_join(files_dir, name) if owned(pid, name, (pid + ".json", pid + ".db")) else None
                if path:
                    with open(path, "wb") as f:
                        f.write(base64.b64decode(encoded))
            except Exception:
                report("restore file")
        for pname, entries in (data.get("prefs") or {}).items():
            try:
                safe_name = os.path.basename(str(pname or "").replace("\\", "/"))
                if safe_name not in (pid, pid + "_prefs", "plugin_" + pid) or safe_name.lower() in RESERVED:
                    continue
                existing = ctx.getSharedPreferences(safe_name, 0).getAll()
                editor = ctx.getSharedPreferences(safe_name, 0).edit()
                for key, value in entries.items():
                    if isinstance(value, bool):
                        editor.putBoolean(key, value)
                    elif isinstance(value, int):
                        current = existing.get(key) if existing is not None else None
                        if current is not None and "Long" in type(current).__name__:
                            editor.putLong(key, int(value))
                        elif -2147483648 <= value <= 2147483647:
                            editor.putInt(key, int(value))
                        else:
                            editor.putLong(key, int(value))
                    elif isinstance(value, float):
                        editor.putFloat(key, float(value))
                    elif isinstance(value, str):
                        editor.putString(key, value)
                editor.apply()
            except Exception:
                report("restore prefs")
    except Exception:
        report(f"restore data {pid}")


@guard("export")
def export(peer_id, selected, include_settings, include_data, restore_state, priv=None, key_id=None):
    info = scan()
    plugins = {}
    settings = {}
    data = {}
    states = {}
    for pid in selected:
        if pid == SELF:
            continue
        found = sources(pid)
        if not found:
            continue
        plugins[pid] = found
        states[pid] = bool(info.get(pid, {}).get("enabled", True))
        if include_settings:
            values = settings_of(pid)
            if values:
                settings[pid] = values
        if include_data:
            dumped = dump_data(pid)
            if dumped:
                data[pid] = dumped
    if not plugins:
        error("fwmCore: 0 plugins")
        return
    meta = {"app": SELF, "format": EXT, "restore_state": bool(restore_state), "plugins": {
        pid: {"name": info.get(pid, {}).get("name", pid),
              "version": info.get(pid, {}).get("version", "1.0"),
              "enabled": states[pid],
              "type": info.get(pid, {}).get("type", "python"),
              "cache": info.get(pid, {}).get("cache", 0)}
        for pid in plugins}}
    path = os.path.join(work_dir(), FILENAME)
    with open(path, "wb") as f:
        f.write(pack.build(plugins, settings, data, meta, priv=priv, key_id=key_id))
    if not peer_id:
        peer_id = UserConfig.getInstance(UserConfig.selectedAccount).getClientUserId()
    run_on_ui_thread(lambda: send_document(peer_id, path, caption=f"fwmCore: {len(plugins)}"))
    toast(f"fwmCore: {len(plugins)} → {peer_id}")
    return path


def installable(pid, files):
    single = pid + ".plugin"
    if list(files) == [single]:
        path = os.path.join(work_dir(), single)
        content = files[single]
    else:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, raw in files.items():
                archive.writestr(name, raw)
        path = os.path.join(work_dir(), pid + ".elyx")
        content = out.getvalue()
    with open(path, "wb") as f:
        f.write(content)
    return path


@guard("install")
def install(pid, files, values, data, keep, enabled=True):
    path = installable(pid, files)
    from java.io import File
    engines = PluginsController.getEngines()
    engine = None
    try:
        engine = PluginsController.getPluginEngine(File(path))
    except Exception:
        pass
    if engine is None:
        for key in engines.keySet().toArray():
            candidate = engines.get(key)
            if candidate is not None and candidate.isPlugin(File(path), None):
                engine = candidate
                break
    if engine is None:
        error(f"{pid}: unsupported plugin")
        return

    def finished(err):
        try:
            if err is None:
                if values and plugin_settings:
                    merged = dict(plugin_settings.get_all_settings(pid) or {})
                    merged.update(values)
                    for key, value in merged.items():
                        plugin_settings.set_setting(pid, key, value)
                    PluginsController.getInstance().loadPluginSettings(pid)
                if data:
                    restore_data(pid, data)
                set_plugin_enabled(pid, enabled)
                run_on_ui_thread(lambda: NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.pluginsUpdated))
            toast(f"{pid}: {'OK' if err is None else err}")
        except Exception:
            report("install finish")

    callback = Callback(finished)
    keep.append(callback)
    engine.loadPluginFromFile(path, None, callback, None)


def message_path(message):
    if message is None:
        return None
    candidates = []
    try:
        local = str(message.messageOwner.attachPath or "")
        if local:
            candidates.append(local)
    except Exception:
        pass
    try:
        media = message.messageOwner.media
        doc = media.document if media else None
        if doc is not None and getattr(doc, "localPath", None):
            candidates.append(str(doc.localPath))
    except Exception:
        pass
    try:
        utils = find_class("com.exteragram.messenger.utils.chats.ChatUtils")
        if utils:
            p = utils.getInstance().getPathToMessage(message)
            if p:
                candidates.append(str(p))
    except Exception:
        pass
    try:
        loader = get_file_loader()
        document = message.getDocument()
        if document is not None:
            for full in (True, False):
                p = loader.getPathToAttach(document, full)
                if p is not None:
                    candidates.append(str(p))
            try:
                p = loader.getPathToMessage(message.messageOwner)
                if p is not None:
                    candidates.append(str(p))
            except Exception:
                pass
    except Exception:
        pass
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    try:
        document = message.getDocument()
        if document is not None:
            get_file_loader().loadFile(document, message, 1, 0)
            toast(COMMAND + ": downloading file...")
    except Exception:
        report("download backup")
    return None


def state_text(state):
    return i18n.tr({
        "author": "✓ @fan_world_me (ECDSA P-256)",
        "device": "✓ device key (ECDSA P-256)",
        "unsigned": "⚠ unsigned / без подписи",
        "foreign": "⚠ чужой ключ / foreign key (data is not restored)",
        "invalid": "✗ invalid or modified / подпись неверна",
    }.get(state, "⚠ unknown"), {
        "author": "✓ @fan_world_me (ECDSA P-256)",
        "device": "✓ device key (ECDSA P-256)",
        "unsigned": "⚠ unsigned",
        "foreign": "⚠ foreign key (data is not restored)",
        "invalid": "✗ invalid or modified",
    }.get(state, "⚠ unknown"))


def selection_dialog(title, entries, options, confirm):
    frag = get_last_fragment()
    activity = frag.getParentActivity() if frag else None
    if activity is None:
        error("no active screen")
        return

    def build():
        try:
            from android.view import Gravity
            from android.widget import CheckBox, LinearLayout, ScrollView, TextView

            pad = AndroidUtilities.dp(14)
            root = LinearLayout(activity)
            root.setOrientation(LinearLayout.VERTICAL)
            root.setPadding(pad, pad, pad, pad)
            caption = TextView(activity)
            caption.setText(title)
            caption.setPadding(0, 0, 0, pad)
            root.addView(caption)

            checks = {}
            for pid, label in entries:
                box = CheckBox(activity)
                box.setText(label)
                box.setChecked(True)
                root.addView(box)
                checks[pid] = box
            option_checks = {}
            for key, label, default in options:
                box = CheckBox(activity)
                box.setText(label)
                box.setChecked(default)
                root.addView(box)
                option_checks[key] = box

            scroll = ScrollView(activity)
            scroll.addView(root)
            builder = AlertDialogBuilder(activity)
            builder.set_title("fwmCore")

            def on_ok(dialog, which):
                dialog.dismiss()
                chosen = [pid for pid, box in checks.items() if box.isChecked()]
                chosen_options = {key: box.isChecked() for key, box in option_checks.items()}
                confirm(chosen, chosen_options)

            builder.set_view(scroll, -2)
            builder.set_positive_button("OK", on_ok)
            builder.set_negative_button(i18n.tr("Отмена", "Cancel"), lambda dialog, which: dialog.dismiss())
            builder.show()
        except Exception:
            report("selection dialog")
            fallback_dialog(title, entries, options, confirm)

    run_on_ui_thread(build)


def fallback_dialog(title, entries, options, confirm):
    try:
        frag = get_last_fragment()
        activity = frag.getParentActivity() if frag else None
        builder = AlertDialogBuilder(activity)
        builder.set_title(title)
        builder.set_message("\n".join(label for _, label in entries))
        builder.set_positive_button("OK", lambda dialog, which: (
            dialog.dismiss(),
            confirm([pid for pid, _ in entries], {key: default for key, _, default in options}),
        ))
        builder.set_negative_button(i18n.tr("Отмена", "Cancel"), lambda dialog, which: dialog.dismiss())
        builder.show()
    except Exception:
        report("fallback dialog")


@guard("import")
def offer_import(message, with_settings, with_data, restore_state, force_enable, keep, device_pub=None):
    path = message_path(message)
    if path is None:
        error(COMMAND + ": " + i18n.tr("download the file first / сначала скачай файл", "download the file first"))
        return
    open_import(path, with_settings, with_data, restore_state, force_enable, keep, device_pub)


def open_import(path, with_settings, with_data, restore_state, force_enable, keep, device_pub=None):
    try:
        plugins, settings, data, state, meta = pack.read(path, device_pub=device_pub)
    except Exception:
        report("import read")
        error(COMMAND + ": " + i18n.tr("bad file / файл повреждён", "bad file"))
        return
    if state == "invalid":
        error(COMMAND + ": " + state_text(state))
        return
    plugins.pop(SELF, None)
    info = (meta.get("info") or {}).get("plugins") or {}
    status = state_text(state)
    entries = [(pid, f"{info.get(pid, {}).get('name', pid)} · v{info.get(pid, {}).get('version', '1.0')}") for pid in plugins]
    if not entries:
        error(COMMAND + ": " + status)
        return
    options = [
        ("settings", i18n.tr("Settings / настройки", "Settings"), with_settings),
        ("data", i18n.tr("Data, cache / данные и кэш", "Data and cache"), with_data),
        ("state", i18n.tr("Keep status / сохранить статус", "Keep status"), restore_state),
    ]

    def confirm(selected, chosen):
        for pid in selected:
            files = plugins.get(pid)
            if not files:
                continue
            values = settings.get(pid) if chosen.get("settings") else None
            payload = data.get(pid) if chosen.get("data") and state in ("author", "device") else None
            enabled = bool(info.get(pid, {}).get("enabled", True)) if chosen.get("state") else bool(force_enable)
            run_on_queue(lambda p=pid, f=files, v=values, d=payload, e=enabled: install(p, f, v, d, keep, e))

    selection_dialog(status + "\n" + f"{len(entries)} plugins", entries, options, confirm)
