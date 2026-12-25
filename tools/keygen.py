import hashlib
import json
import pathlib
import secrets

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (
    0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
    0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
)
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def inv(value, mod=P):
    return pow(value, -1, mod)


def add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if p1 == p2:
        slope = (3 * x1 * x1 + A) * inv(2 * y1) % P
    else:
        slope = (y2 - y1) * inv((x2 - x1) % P) % P
    x3 = (slope * slope - x1 - x2) % P
    y3 = (slope * (x1 - x3) - y1) % P
    return (x3, y3)


def mul(scalar, point=G):
    result = None
    current = point
    while scalar:
        if scalar & 1:
            result = add(result, current)
        current = add(current, current)
        scalar >>= 1
    return result


def public_key(priv_hex):
    point = mul(int(priv_hex, 16))
    return "04" + f"{point[0]:064x}{point[1]:064x}"


def main():
    root = pathlib.Path(__file__).resolve().parent.parent
    priv_int = secrets.randbelow(N - 1) + 1
    priv_hex = f"{priv_int:064x}"
    pub_hex = public_key(priv_hex)
    secret = {"key_id": "fwmCore-1", "priv": priv_hex, "pub": pub_hex}
    secret_path = root / "tools" / "fwmcore_private.json"
    secret_path.write_text(json.dumps(secret, indent=1) + "\n", encoding="utf-8")
    pub_path = root / "src_plugin" / "src" / "pubkey.py"
    pub_path.write_text(
        'KEY_ID = "fwmCore-1"\n'
        f'AUTHOR_KEY = "{pub_hex}"\n',
        encoding="utf-8",
    )
    print("private:", secret_path)
    print("public :", pub_path)
    print("fingerprint:", hashlib.sha256(bytes.fromhex(pub_hex)).hexdigest()[:16])
    print("DO NOT put fwmcore_private.json into .elyx or any public repo")


if __name__ == "__main__":
    main()
