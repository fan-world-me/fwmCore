import os
import shutil
import subprocess
import threading
import time
from collections import deque

from .safe import report

SELF = "fwmCore"
MAX_CMD = 4096
MAX_OUTPUT = 8000
TIMEOUT = 20
LOG_LIMIT = 60
PRIVILEGED = ("sdk", "java", "rish", "su")
RISH_SCRIPT = """#!/system/bin/sh
BASEDIR=$(dirname "$0")
DEX="$BASEDIR"/rish_shizuku.dex
if [ ! -f "$DEX" ]; then
  echo "Cannot find $DEX"
  exit 1
fi
if [ "$(getprop ro.build.version.sdk)" -ge 34 ] && [ -w "$DEX" ]; then
  chmod 400 "$DEX"
fi
exec /system/bin/app_process -Djava.class.path="$DEX" /system/bin --nice-name=fwmCore_rish rikka.shizuku.shell.ShizukuShellLoader "$@"
"""
SHIZUKU_PKG = "moe.shizuku.privileged.api"

log = deque(maxlen=LOG_LIMIT)
last_backend = "none"
_rish_cache = None


def clean_cmd(cmd):
    if not isinstance(cmd, str):
        return ""
    text = cmd.strip().replace("\x00", "")
    return text[:MAX_CMD]


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _normalize(result):
    if isinstance(result, tuple) and len(result) >= 2:
        try:
            code = int(result[0])
        except Exception:
            code = -1
        return code, _text(result[1])
    if isinstance(result, dict):
        code = result.get("code", result.get("exit_code", result.get("returncode", -1)))
        out = result.get("output", result.get("stdout", result.get("out", result.get("result", ""))))
        err = result.get("stderr", result.get("error", ""))
        try:
            code = int(code)
        except Exception:
            code = -1
        return code, (_text(out) + ("\n" + _text(err) if err else "")).strip()
    if isinstance(result, bool):
        return (0 if result else 1), ""
    return (0 if result is None else -1), _text(result)


def _sdk_module():
    try:
        from elyx import import_module as elyx_import
        mod = elyx_import("shizuku")
        if mod is not None:
            return mod
    except Exception:
        pass
    try:
        import shizuku as mod
        return mod
    except Exception:
        return None


def _sdk_call(mod, cmd):
    for name in ("sh", "run", "shell", "exec", "execute", "command"):
        fn = getattr(mod, name, None)
        if not callable(fn):
            continue
        try:
            return _normalize(fn(cmd))
        except TypeError:
            continue
        except Exception:
            return None
    return None


def _java_permission():
    try:
        from android.content.pm import PackageManager
        from rikka.shizuku import Shizuku
        granted = PackageManager.PERMISSION_GRANTED
        return Shizuku.checkSelfPermission() == granted, Shizuku
    except Exception:
        return False, None


def _read_stream(stream):
    try:
        data = stream.read()
        if isinstance(data, bytes):
            return data.decode("utf-8", "replace")
        return _text(data)
    except Exception:
        return ""
    finally:
        try:
            stream.close()
        except Exception:
            pass


def _collect(proc, streams, timeout):
    output = [""] * len(streams)
    code = [-1]

    def read(index, stream):
        output[index] = _read_stream(stream)

    def wait():
        try:
            code[0] = int(proc.waitFor())
        except Exception:
            pass

    threads = [threading.Thread(target=read, args=item, daemon=True) for item in enumerate(streams)]
    threads.append(threading.Thread(target=wait, daemon=True))
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout
    for thread in threads:
        thread.join(max(0, deadline - time.monotonic()))
    expired = any(thread.is_alive() for thread in threads)
    if expired:
        try:
            proc.destroy()
        except Exception:
            report("shz destroy")
    text = "\n".join(part for part in output if part).strip()
    if expired:
        return -1, ("timeout\n" + text).strip()
    return code[0], text


def _limited(fn, timeout):
    result = []

    def work():
        try:
            result.append(fn())
        except Exception:
            report("shz sdk")

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return -1, "timeout"
    return result[0] if result else None


def _java_call(cmd, timeout):
    ok, shizuku = _java_permission()
    if not ok or shizuku is None:
        return None
    proc = shizuku.newProcess(["/system/bin/sh", "-c", cmd], None, None)
    return _collect(proc, (proc.getInputStream(), proc.getErrorStream()), timeout)


def _private_dir():
    base = os.path.join("/sdcard", "Android", "data", _package_name(), "files", SELF)
    try:
        os.makedirs(base, exist_ok=True)
        if os.path.isdir(base):
            return base
    except Exception:
        pass
    try:
        from file_utils import get_files_dir
        base = os.path.join(get_files_dir(), SELF)
    except Exception:
        base = os.path.join("/sdcard", "Android", "data", "com.exteragram.messenger", "files", SELF)
    try:
        os.makedirs(base, exist_ok=True)
    except Exception:
        pass
    return base


def _package_name():
    try:
        from org.telegram.messenger import ApplicationLoader
        return str(ApplicationLoader.applicationContext.getPackageName())
    except Exception:
        return "com.exteragram.messenger"


def _shizuku_apk():
    try:
        from org.telegram.messenger import ApplicationLoader
        pm = ApplicationLoader.applicationContext.getPackageManager()
        try:
            pkg = pm.getPermissionInfo("moe.shizuku.manager.permission.API_V23", 0).packageName
        except Exception:
            pkg = SHIZUKU_PKG
        source = str(pm.getApplicationInfo(pkg, 0).sourceDir)
        return source if os.path.isfile(source) else None
    except Exception:
        return None


def _rish_from_apk(source):
    try:
        import zipfile
        script = dex = None
        with zipfile.ZipFile(source) as archive:
            for name in archive.namelist():
                if name == "assets/rish":
                    script = archive.read(name)
                elif name == "assets/rish_shizuku.dex":
                    dex = archive.read(name)
        return script, dex
    except Exception:
        report("rish apk")
        return None, None


def _rish_files():
    global _rish_cache
    source = _shizuku_apk()
    if not source:
        return None, None
    try:
        stamp = (source, os.path.getmtime(source))
        if _rish_cache and _rish_cache[0] == stamp and all(map(os.path.isfile, _rish_cache[1])):
            return _rish_cache[1]
        _, dex = _rish_from_apk(source)
        if not dex or len(dex) < 1000:
            return None, None
        target_dir = _private_dir()
        paths = (os.path.join(target_dir, "rish"), os.path.join(target_dir, "rish_shizuku.dex"))
        for path, content in zip(paths, (RISH_SCRIPT.encode("utf-8"), dex)):
            if os.path.exists(path):
                os.remove(path)
            with open(path, "wb") as f:
                f.write(content)
        os.chmod(paths[1], 0o400)
        _rish_cache = (stamp, paths)
        return paths
    except Exception:
        report("rish prepare")
        return None, None


def _spawn(argv, env=None, timeout=TIMEOUT):
    try:
        result = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            env=env,
        )
        out = _text(result.stdout)
        err = _text(result.stderr)
        return int(result.returncode), (out + ("\n" + err if err else "")).strip()
    except subprocess.TimeoutExpired as exc:
        return -1, "timeout\n" + _text(exc.stdout) + _text(exc.stderr)
    except Exception:
        return None


def _spawn_java(argv, env=None, timeout=TIMEOUT):
    try:
        from java.lang import ProcessBuilder, String
        builder = ProcessBuilder([String(x) for x in argv])
        builder.redirectErrorStream(True)
        if env:
            vars_map = builder.environment()
            for key, value in env.items():
                vars_map.put(String(key), String(value))
        proc = builder.start()
        return _collect(proc, (proc.getInputStream(),), timeout)
    except Exception:
        return None


def _exec(argv, env=None, timeout=TIMEOUT):
    result = _spawn(argv, env, timeout)
    return result if result is not None else _spawn_java(argv, env, timeout)


def _rish_call(cmd, timeout):
    script_path, dex_path = _rish_files()
    if not script_path or not dex_path:
        return None
    env = dict(os.environ)
    env["RISH_APPLICATION_ID"] = _package_name()
    argv = ["/system/bin/sh", script_path, "-c"]
    result = _exec(argv + [cmd], env, timeout)
    if result is None or result[0] == 0:
        return result
    # команда упала: проверяем, жив ли сам Shizuku, чтобы не терять фолбэк на su/sh
    check = _exec(argv + ["id -u"], env, 8)
    lines = check[1].split() if check else []
    if check and check[0] == 0 and lines and lines[-1] in ("0", "2000"):
        return result
    return None


def _su_call(cmd, timeout):
    for binary in ("/system/xbin/su", "/system/bin/su", "su"):
        if binary != "su" and not os.path.exists(binary):
            continue
        result = _exec([binary, "-c", cmd], None, timeout)
        if result is not None:
            return result
    return None


def _sh_call(cmd, timeout):
    shell = "/system/bin/sh" if os.path.exists("/system/bin/sh") else shutil.which("sh")
    if shell is None:
        return None
    return _exec([shell, "-c", cmd], None, timeout)


def status():
    info = {"sdk": False, "java": False, "rish": False, "su": False, "sh": False, "uid": "?"}
    mod = _sdk_module()
    if mod is not None:
        info["sdk"] = True
        for name in ("get_uid", "getUid"):
            fn = getattr(mod, name, None)
            if callable(fn):
                try:
                    info["uid"] = str(fn())
                except Exception:
                    pass
                break
    ok, _ = _java_permission()
    info["java"] = bool(ok)
    script, dex = _rish_files()
    info["rish"] = bool(script and dex)
    info["su"] = any(os.path.exists(p) for p in ("/system/xbin/su", "/system/bin/su"))
    info["sh"] = os.path.exists("/system/bin/sh") or shutil.which("sh") is not None
    available = [name for name in PRIVILEGED + ("sh",) if info.get(name)]
    info["backend"] = available[0] if available else "none"
    info["privileged"] = info["backend"] in PRIVILEGED
    return info


def record(pid, cmd, code, output, backend):
    log.append({
        "time": time.strftime("%F %T"),
        "pid": str(pid or SELF),
        "cmd": cmd[:1000],
        "code": code,
        "output": output[:MAX_OUTPUT],
        "backend": backend,
        "privileged": backend in PRIVILEGED,
    })


def format_log(limit=30):
    lines = []
    for item in list(log)[-limit:]:
        head = f"[{item['time']}] {item['pid']} · {item['backend']} · exit {item['code']}"
        lines.append(head + "\n$ " + item["cmd"] + "\n" + item["output"][:1500])
    return "\n\n".join(lines) if lines else "OK"


def clear_log():
    log.clear()


def last_result():
    return list(log)[-1] if log else None


def run(cmd, pid=SELF, timeout=TIMEOUT, allow_unprivileged=True, quiet=False):
    global last_backend
    command = clean_cmd(cmd)
    if not command:
        return -1, "empty command"
    attempts = []
    backends = [
        ("sdk", lambda: (lambda m: _limited(lambda: _sdk_call(m, command), timeout) if m else None)(_sdk_module())),
        ("java", lambda: _java_call(command, timeout)),
        ("rish", lambda: _rish_call(command, timeout)),
        ("su", lambda: _su_call(command, timeout)),
    ]
    if allow_unprivileged:
        backends.append(("sh", lambda: _sh_call(command, timeout)))
    for name, fn in backends:
        try:
            result = fn()
        except Exception as exc:
            result = None
            attempts.append(f"{name}: {exc}")
        if result is None:
            continue
        code, output = _normalize(result)
        last_backend = name
        if not quiet:
            record(pid, command, code, output, name)
        return code, output
    detail = "; ".join(attempts) or "no backend"
    last_backend = "none"
    if not quiet:
        record(pid, command, -1, detail, "none")
    return -1, detail


def probe():
    code, output = run("id -u", timeout=8, allow_unprivileged=False, quiet=True)
    lines = [line.strip() for line in _text(output).splitlines() if line.strip()]
    if code == 0 and lines and lines[-1] in ("0", "2000"):
        return "ok"
    return "off" if _shizuku_apk() else "missing"
