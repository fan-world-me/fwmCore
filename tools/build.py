import hashlib
import json
import pathlib
import re
import sys
import zipfile

root = pathlib.Path(__file__).resolve().parent.parent
source = root / "src_plugin"
target = root / "dist" / "fwmCore.elyx"
sys.path.insert(0, str(source))
from src import sig

ADAPTED = {
    "src/adblock.py": ("1.0.0", "AdBlock.plugin (@kvucoPlugins)"),
    "src/sponsor_dex.py": ("1.0.0", "hide_proxy_sponsor__1_.plugin (@RnPlugins)"),
    "src/backup.py": ("1.0.0", "max_cactus_export.plugin"),
}
VERSION = re.search(r'^version:\s*"?([^"\r\n]+)"?', (source / "metainfo.yml").read_text(encoding="utf-8"), re.M).group(1)
secret = json.loads((root / "tools" / "fwmcore_private.json").read_text(encoding="utf-8"))
files = {}
for path in sorted(source.rglob("*")):
    if not path.is_file() or "__pycache__" in path.parts or path.name == "integrity_data.py":
        continue
    files[path.relative_to(source).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()

manifest = {
    "version": VERSION,
    "files": files,
    "modules": {name: {"version": ver, "upstream": upstream, "sha256": files[name]}
                for name, (ver, upstream) in ADAPTED.items()},
}
sig.sign_manifest(manifest, secret["priv"])
(source / "src" / "integrity_data.py").write_text(
    "MANIFEST = " + json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
    encoding="utf-8",
)

target.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(source.rglob("*")):
        if "__pycache__" not in path.parts:
            archive.write(path, path.relative_to(source))
print(target, "files:", len(files), "version:", VERSION, "key:", manifest["key"])
