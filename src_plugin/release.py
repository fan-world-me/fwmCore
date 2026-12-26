#!/usr/bin/env python3
"""Сборка релиза fwmCore локально (только стандартная библиотека Python).

python release.py fwmCore.elyx --author-key author.key --channel ID --post N --notes "что нового"

zwy.key (ключ для ZwyLib) создаётся при первом запуске. Никому его не отправляй и сделай копию.
"""
import argparse, base64, hashlib, io, json, os, secrets, struct, sys, tempfile, zipfile

SPKI = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")


def der(raw):
    def num(b):
        b = b.lstrip(b"\0") or b"\0"
        if b[0] & 0x80:
            b = b"\0" + b
        return b"\x02" + bytes([len(b)]) + b
    body = num(raw[:32]) + num(raw[32:])
    return b"\x30" + bytes([len(body)]) + body


def main():
    a = argparse.ArgumentParser()
    a.add_argument("elyx")
    a.add_argument("--author-key", required=True)
    a.add_argument("--channel", type=int, required=True)
    a.add_argument("--post", type=int, required=True)
    a.add_argument("--url", help="по умолчанию файл из GitHub Release с тегом vВЕРСИЯ")
    a.add_argument("--notes", default="")
    a.add_argument("--zwy-key", default="zwy.key")
    args = a.parse_args()

    with zipfile.ZipFile(args.elyx) as z:
        infos = z.infolist()
        files = {i.filename: z.read(i) for i in infos}

    work = tempfile.mkdtemp()
    os.makedirs(os.path.join(work, "src"))
    for name in ("src/__init__.py", "src/sig.py", "src/pubkey.py", "src/integrity_data.py"):
        with open(os.path.join(work, name), "wb") as f:
            f.write(files[name])
    sys.path.insert(0, work)
    from src import sig
    from src.integrity_data import MANIFEST

    author = open(args.author_key).read().strip()
    if sig.public_key(author) != sig.AUTHOR_KEY:
        sys.exit("author key не подходит к pubkey.py")
    if not os.path.exists(args.zwy_key):
        with open(args.zwy_key, "w") as f:
            f.write(sig.generate_key()[0])
        print("создан", args.zwy_key)
    zkey = open(args.zwy_key).read().strip()
    zpub = base64.b64encode(SPKI + bytes.fromhex(sig.public_key(zkey))).decode()

    def set_line(name, key, value):
        lines = files[name].decode("utf-8").split("\n")
        end = "\r" if lines[0].endswith("\r") else ""
        for i, line in enumerate(lines):
            if line.startswith(key + " = "):
                lines[i] = f"{key} = {value}{end}"
                break
        else:
            at = next(i for i, line in enumerate(lines) if line.startswith("LINKS = "))
            lines.insert(at, f"{key} = {value}{end}")
        files[name] = "\n".join(lines).encode("utf-8")

    set_line("src/main.py", "__update_pubkey__", json.dumps(zpub))
    set_line("src/zwy.py", "CHANNEL_ID", args.channel)
    set_line("src/zwy.py", "POST_ID", args.post)

    manifest = {k: v for k, v in MANIFEST.items() if k not in ("signature", "key", "signed_by", "pub")}
    manifest["files"] = {n: hashlib.sha256(d).hexdigest() for n, d in files.items()
                         if not n.endswith("/") and n != "src/integrity_data.py"}
    sig.sign_manifest(manifest, author)
    files["src/integrity_data.py"] = ("MANIFEST = " + json.dumps(manifest, indent=1, ensure_ascii=False) + "\n").encode()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in infos:
            z.writestr(i, files[i.filename])
    data = buf.getvalue()  # комментарий пустой, последние 2 байта = его длина
    raw = base64.b64decode(sig.sign(b"zwysig-v1\0elyx\0" + data, zkey))
    comment = b"zwysig:" + base64.b64encode(der(raw))
    data = data[:-2] + struct.pack("<H", len(comment)) + comment

    os.makedirs("release", exist_ok=True)
    with open("release/fwmCore.elyx", "wb") as f:
        f.write(data)
    url = args.url or f"https://github.com/fan-world-me/fwmCore/releases/download/v{manifest['version']}/fwmCore.elyx"
    updates = {"files": {}, "update": {"version": manifest["version"], "url": url,
                                       "sha256": hashlib.sha256(data).hexdigest(), "notes": args.notes}}
    sig.sign_manifest(updates, author)
    with open("release/updates.json", "w", encoding="utf-8") as f:
        json.dump(updates, f, indent=1, ensure_ascii=False)
    print("готово: release/fwmCore.elyx и release/updates.json, версия", manifest["version"])


if __name__ == "__main__":
    main()
