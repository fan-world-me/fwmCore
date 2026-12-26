from packaging.version import Version

from org.telegram.messenger import BuildVars

from .logs import logger


def is_client_version_sufficient(version_to_compare: str) -> bool:
    try:
        return Version(BuildVars.BUILD_VERSION_STRING) >= Version(version_to_compare)
    except Exception:
        logger.error(f"Failed to compare the client version with '{version_to_compare}':", exc_info=True)
    return False
