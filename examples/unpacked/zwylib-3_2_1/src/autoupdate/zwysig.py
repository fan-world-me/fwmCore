import ast
import struct


class SignatureFormatError(ValueError):
    pass


def split_signed_file(data: bytes) -> tuple[bytes, str | None]:
    if data.startswith(ZIP_LOCAL_HEADER):
        return split_elyx(data)
    return split_plugin(data)


def split_plugin(data: bytes) -> tuple[bytes, str | None]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise SignatureFormatError("Plugin file is not UTF-8.") from e

    lines = text.replace("\r\n", "\n").rstrip().split("\n")
    signature = None
    if lines[-1].startswith(PLUGIN_SIGNATURE_PREFIX):
        signature = lines.pop()[len(PLUGIN_SIGNATURE_PREFIX):].strip() or None
    body = "\n".join(lines).rstrip()
    return PLUGIN_DOMAIN + body.encode("utf-8"), signature


def split_elyx(data: bytes) -> tuple[bytes, str | None]:
    eocd = find_eocd(data)
    comment = data[eocd + EOCD_SIZE:]
    signature = None
    if comment.startswith(ELYX_SIGNATURE_PREFIX):
        try:
            signature = comment[len(ELYX_SIGNATURE_PREFIX):].decode("ascii").strip() or None
        except UnicodeDecodeError as e:
            raise SignatureFormatError("Signature in the archive comment is not ASCII.") from e
    return ELYX_DOMAIN + unsigned_elyx(data, eocd), signature


def find_eocd(data: bytes) -> int:
    tail_start = max(0, len(data) - EOCD_SIZE - MAX_COMMENT_SIZE)
    eocd = data.rfind(EOCD_SIGNATURE, tail_start)
    if eocd < 0 or len(data) - eocd < EOCD_SIZE:
        raise SignatureFormatError("Archive has no end of central directory.")
    if data.rfind(ZIP64_LOCATOR_SIGNATURE, max(0, eocd - ZIP64_LOCATOR_SIZE), eocd) >= 0:
        raise SignatureFormatError("Zip64 archives are not supported.")

    disk, cd_disk, disk_entries, total_entries, cd_size, cd_offset, comment_size = struct.unpack(
        "<HHHHIIH", data[eocd + 4:eocd + EOCD_SIZE]
    )
    if disk or cd_disk or disk_entries != total_entries:
        raise SignatureFormatError("Multi-disk archives are not supported.")
    if 0xFFFF in (disk_entries, total_entries) or 0xFFFFFFFF in (cd_size, cd_offset):
        raise SignatureFormatError("Zip64 archives are not supported.")
    if eocd + EOCD_SIZE + comment_size != len(data):
        raise SignatureFormatError("Archive has data after its comment.")
    if cd_offset + cd_size != eocd:
        raise SignatureFormatError("Central directory does not end where the archive ends.")
    return eocd


def unsigned_elyx(data: bytes, eocd: int) -> bytes:
    return data[:eocd + EOCD_SIZE - 2] + b"\0\0"


def signed_plugin(data: bytes, signature: str) -> bytes:
    body = split_plugin(data)[0][len(PLUGIN_DOMAIN):]
    return body + f"\n\n{PLUGIN_SIGNATURE_PREFIX} {signature}\n".encode("utf-8")


def signed_elyx(data: bytes, signature: str) -> bytes:
    comment = ELYX_SIGNATURE_PREFIX + signature.encode("ascii")
    return unsigned_elyx(data, find_eocd(data))[:-2] + struct.pack("<H", len(comment)) + comment


def read_pubkeys(source: str) -> list[str]:
    for node in ast.parse(source).body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id != PUBKEY_VARIABLE:
            continue
        values = node.value.elts if isinstance(node.value, (ast.List, ast.Tuple)) else [node.value]
        return [value.value.strip() for value in values if isinstance(value, ast.Constant) and isinstance(value.value, str)]
    return []


PLUGIN_DOMAIN = b"zwysig-v1\0plugin\0"
ELYX_DOMAIN = b"zwysig-v1\0elyx\0"
PLUGIN_SIGNATURE_PREFIX = "# zwysig:"
ELYX_SIGNATURE_PREFIX = b"zwysig:"
PUBKEY_VARIABLE = "__update_pubkey__"
ZIP_LOCAL_HEADER = b"PK\x03\x04"
EOCD_SIGNATURE = b"PK\x05\x06"
ZIP64_LOCATOR_SIGNATURE = b"PK\x06\x07"
EOCD_SIZE = 22
ZIP64_LOCATOR_SIZE = 20
MAX_COMMENT_SIZE = 0xFFFF