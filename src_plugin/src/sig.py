import base64
import hashlib
import json
import os
import secrets

from .pubkey import AUTHOR_KEY, KEY_ID

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (
    0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
    0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
)
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def _inv(value, mod=P):
    return pow(value, -1, mod)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if p1 == p2:
        slope = (3 * x1 * x1 + A) * _inv(2 * y1) % P
    else:
        slope = (y2 - y1) * _inv((x2 - x1) % P) % P
    x3 = (slope * slope - x1 - x2) % P
    y3 = (slope * (x1 - x3) - y1) % P
    return (x3, y3)


def _mul(scalar, point=G):
    result = None
    current = point
    while scalar:
        if scalar & 1:
            result = _add(result, current)
        current = _add(current, current)
        scalar >>= 1
    return result


def _on_curve(point):
    if point is None:
        return False
    x, y = point
    return 0 <= x < P and 0 <= y < P and (y * y - x * x * x - A * x - B) % P == 0


def _digest(data):
    return hashlib.sha256(data).digest()


def _int(data):
    return int.from_bytes(data, "big")


def public_key(priv_hex):
    point = _mul(int(priv_hex, 16))
    return "04" + f"{point[0]:064x}{point[1]:064x}"


def generate_key():
    priv = secrets.randbelow(N - 1) + 1
    priv_hex = f"{priv:064x}"
    return priv_hex, public_key(priv_hex)


def sign(data, priv_hex):
    digest = _int(_digest(data))
    priv = int(priv_hex, 16)
    while True:
        k = secrets.randbelow(N - 1) + 1
        point = _mul(k)
        r = point[0] % N
        if r == 0:
            continue
        s = (_inv(k, N) * (digest + r * priv)) % N
        if s == 0:
            continue
        s = min(s, N - s)
        return base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()


def verify(data, signature, pub_hex=AUTHOR_KEY):
    try:
        raw = base64.b64decode(signature, validate=True)
        if len(raw) != 64:
            return False
        r = _int(raw[:32])
        s = _int(raw[32:])
        if not (1 <= r < N and 1 <= s < N):
            return False
        pub = bytes.fromhex(pub_hex)
        if len(pub) != 65 or pub[0] != 4:
            return False
        point = (_int(pub[1:33]), _int(pub[33:]))
        if not _on_curve(point) or _mul(N, point) is not None:
            return False
        digest = _int(_digest(data))
        w = _inv(s, N)
        u1 = (digest * w) % N
        u2 = (r * w) % N
        check = _add(_mul(u1), _mul(u2, point))
        return check is not None and check[0] % N == r
    except Exception:
        return False


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def manifest_payload(manifest):
    payload = {"version": manifest.get("version", 2), "files": manifest["files"]}
    for key in ("release", "update", "modules", "notes", "url", "sha256"):
        if key in manifest:
            payload[key] = manifest[key]
    return canonical(payload)


def sign_manifest(manifest, priv_hex, key_id=KEY_ID):
    data = manifest_payload(manifest)
    key = key_id or "fwmCore-device"
    manifest["signature"] = sign(data, priv_hex)
    manifest["key"] = key
    manifest["signed_by"] = "@fan_world_me" if key == KEY_ID else "device"
    manifest["pub"] = public_key(priv_hex)
    return manifest


def verify_manifest(manifest, device_pub=None):
    signature = manifest.get("signature")
    if not signature:
        return "unsigned"
    data = manifest_payload(manifest)
    if verify(data, signature, AUTHOR_KEY):
        return "author"
    pub = manifest.get("pub")
    if device_pub and pub and pub == device_pub and verify(data, signature, device_pub):
        return "device"
    if pub and verify(data, signature, pub):
        return "foreign"
    return "invalid"


def device_key_path():
    from file_utils import get_files_dir
    return os.path.join(get_files_dir(), "fwmCore", "device.key")


def load_device_priv():
    try:
        path = device_key_path()
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                return f.read().strip() or None
    except Exception:
        pass
    return None


def save_device_priv(priv):
    try:
        path = device_key_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(priv)
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
        return True
    except Exception:
        return False
