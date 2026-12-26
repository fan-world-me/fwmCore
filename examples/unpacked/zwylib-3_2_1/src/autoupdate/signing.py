import os
import base64

from java.security import KeyFactory, Signature
from java.security.spec import X509EncodedKeySpec

from ..core.meta import __id__, AUTHOR_PUBKEYS, DATA_DIRECTORY
from ..utils.logs import au_logger
from ..utils.plugin import PluginRegistry
from .zwysig import SignatureFormatError, read_pubkeys, split_signed_file


def check_update_signature(plugin_id: str, data: bytes) -> str | None:
    declared = read_installed_pubkeys(plugin_id)
    try:
        message, signature = split_signed_file(data)
    except SignatureFormatError as e:
        au_logger.warning(f"Update file of '{plugin_id}' has a broken signature format: {e}")
        return BLOCK_REASON_SIGNATURE

    if signature is not None and any(verify(message, signature, key) for key in declared or AUTHOR_PUBKEYS):
        return None
    return BLOCK_REASON_SIGNATURE if declared else BLOCK_REASON_UNSIGNED


def read_installed_pubkeys(plugin_id: str) -> list[str]:
    path = PluginRegistry.get_plugin_path(plugin_id)
    try:
        with open(path, encoding="utf-8") as file:
            return read_pubkeys(file.read())
    except Exception:
        au_logger.warning(f"Failed to read the update keys of '{plugin_id}' from '{path}':", exc_info=True)
        return []


def verify(message: bytes, signature: str, pubkey: str) -> bool:
    try:
        key = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(base64.b64decode(pubkey)))
        verifier = Signature.getInstance(SIGNATURE_ALGORITHM)
        verifier.initVerify(key)
        verifier.update(message)
        return bool(verifier.verify(base64.b64decode(signature)))
    except Exception:
        au_logger.debug("Signature check failed:", exc_info=True)
        return False


def save_verified_copy(plugin_id: str, source_path: str, data: bytes) -> str:
    os.makedirs(VERIFIED_DIRECTORY, exist_ok=True)
    path = os.path.join(VERIFIED_DIRECTORY, plugin_id + os.path.splitext(source_path)[1])
    with open(path, "wb") as file:
        file.write(data)
    return path


def discard_verified_copy(path: str | None):
    if path and os.path.dirname(path) == VERIFIED_DIRECTORY:
        try:
            os.remove(path)
        except OSError:
            pass


SIGNATURE_ALGORITHM = "SHA256withECDSA"
BLOCK_REASON_SIGNATURE = "signature"
BLOCK_REASON_UNSIGNED = "unsigned"
VERIFIED_DIRECTORY = os.path.join(DATA_DIRECTORY, __id__, "updates")