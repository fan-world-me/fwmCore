import json
import pathlib
import re
import zipfile

root = pathlib.Path(__file__).resolve().parent.parent
target = root / "dist" / "fwmCore-source.zip"
secret_path = root / "tools" / "fwmcore_private.json"
secret = json.loads(secret_path.read_text(encoding="utf-8")) if secret_path.exists() else {}
needles = [secret["priv"]] if isinstance(secret.get("priv"), str) and len(secret["priv"]) > 32 else []

include = [
    "README.md",
    "PROJECT.md",
    "LICENSE",
    ".gitignore",
    "dist/fwmCore.elyx",
]
include += sorted(str(p.relative_to(root)).replace("\\", "/")
                  for p in (root / "src_plugin").rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts)
include += sorted(str(p.relative_to(root)).replace("\\", "/")
                  for p in (root / "tools").glob("*.py"))

forbidden = (".git", "examples", "fwmcore_private.json", "fwncore_private.json", "__pycache__")
assert all(not any(part in forbidden for part in name.split("/")) for name in include)
assert all((root / name).is_file() for name in include)

target.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    for name in include:
        data = (root / name).read_bytes()
        text = data.decode("utf-8", "replace")
        for needle in needles:
            if needle in text or needle.encode() in data:
                raise RuntimeError(f"SECRET LEAK in {name}: {needle[:16]}")
        archive.writestr("fwmCore/" + name, data)

with zipfile.ZipFile(target) as archive:
    bad = archive.testzip()
    assert bad is None, bad
    names = archive.namelist()
    assert not any("private" in n.lower() or ".git/" in n or "examples/" in n for n in names)
    for info in archive.infolist():
        for needle in needles:
            assert needle.encode() not in archive.read(info.filename)

print(f"{target} · {len(names)} files · {target.stat().st_size} bytes · secrets: OK")
