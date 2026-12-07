import logging
import os

import minecraft_launcher_lib as mll

from utils.file_paths import MINECRAFT_DIRECTORY, VERSIONS_DIRECTORY
from minecraft_api.minecraft import ALL_RELEASE_VERSIONS
from minecraft_api.fabric import install_version

logger = logging.getLogger(__name__)


def _find_fabric_version_id(minecraft_version: str) -> str | None:
    for name in sorted(os.listdir(VERSIONS_DIRECTORY), reverse=True):
        if name.startswith("fabric-loader") and name.split("-")[-1] == minecraft_version:
            return name
    return None


def ensure_installed(instance_type: str, version: str) -> str:
    """Makes sure the version (game, libraries, assets, Java runtime) is installed.
    Returns the version id to launch."""
    version_id = ALL_RELEASE_VERSIONS[0] if version == "latest" else version

    if instance_type == "Fabric":
        version_id = _find_fabric_version_id(version_id) or install_version(VERSIONS_DIRECTORY, minecraft_version=version_id)

    # Also resolves "inheritsFrom" for Fabric and skips what is already present
    mll.install.install_minecraft_version(version_id, str(MINECRAFT_DIRECTORY))
    return version_id
