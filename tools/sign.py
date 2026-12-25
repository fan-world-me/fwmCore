import argparse
import hashlib
import io
import json
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src_plugin"))

from src import pack, sig


def load_private(path=None):
    target = pathlib.Path(path) if path else ROOT / "tools" / "fwmcore_private.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    if sig.public_key(data["priv"]) != data.get("pub"):
        raise ValueError("private key does not match public key")
    return data["priv"], data["key_id"]


def sign_backup(path, priv, key_id):
    source = pathlib.Path(path)
    with zipfile.ZipFile(source) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    manifest = json.loads(dict((i.filename, d) for i, d in entries)["manifest.json"])
    manifest = {k: v for k, v in manifest.items() if k not in ("signature", "key", "signed_by", "pub")}
    sig.sign_manifest(manifest, priv, key_id)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for info, data in entries:
            if info.filename == "manifest.json":
                archive.writestr("manifest.json", json.dumps(manifest, indent=1))
            else:
                archive.writestr(info, data)
    source.write_bytes(out.getvalue())
    return manifest


def sign_hashes(target, priv, key_id):
    source = pathlib.Path(target)
    if source.is_dir():
        files = {}
        for path in sorted(source.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                files[path.relative_to(source).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    else:
        files = {source.name: hashlib.sha256(source.read_bytes()).hexdigest()}
    manifest = {"version": 2, "files": files}
    sig.sign_manifest(manifest, priv, key_id)
    return manifest


def main():
    parser = argparse.ArgumentParser(description="Sign fwmCore backups or plugin hash lists")
    parser.add_argument("action", choices=["sign-backup", "verify-backup", "sign-hashes"])
    parser.add_argument("path")
    parser.add_argument("--key", help="path to private key JSON")
    parser.add_argument("--out", help="output path for sign-hashes")
    args = parser.parse_args()

    if args.action == "sign-backup":
        priv, key_id = load_private(args.key)
        manifest = sign_backup(args.path, priv, key_id)
        print("signed:", args.path, "files:", len(manifest["files"]), "key:", manifest["key"])
    elif args.action == "verify-backup":
        plugins, settings, data, state, meta = pack.read(args.path)
        print("state:", state, "plugins:", sorted(plugins), "settings:", sorted(settings), "data:", sorted(data))
        print("key:", meta["manifest"].get("key"), "signed_by:", meta["manifest"].get("signed_by"))
        print("info:", meta["info"])
    else:
        priv, key_id = load_private(args.key)
        manifest = sign_hashes(args.path, priv, key_id)
        raw = json.dumps(manifest, indent=1, ensure_ascii=False) + "\n"
        out = pathlib.Path(args.out) if args.out else pathlib.Path(args.path + ".hashes.json")
        out.write_text(raw, encoding="utf-8")
        print("hashes signed:", out, "files:", len(manifest["files"]))


if __name__ == "__main__":
    main()
