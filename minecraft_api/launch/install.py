import logging

import minecraft_launcher_lib as mll

from utils.file_paths import MINECRAFT_DIRECTORY
from minecraft_api.minecraft import ALL_RELEASE_VERSIONS
from minecraft_api.fabric import install_fabric_version, find_installed_fabric_version

logger = logging.getLogger(__name__)


def ensure_installed(instance_type: str, version: str) -> str:
    """
    Makes sure the version (game, libraries, assets, Java runtime) is installed.
    Returns the version id to launch.
    """
    version_id = ALL_RELEASE_VERSIONS[0] if version == "latest" else version

    if instance_type == "Fabric":
        fabric_version_id = find_installed_fabric_version(version_id)

        if fabric_version_id:
            version_id = fabric_version_id
        else:  # No fabric version was found for this Minecraft version. Then it is installed.
            logger.info(f'Installing fabric "{version_id}"')
            version_id = install_fabric_version(minecraft_version=version_id)

    # Also resolves "inheritsFrom" for Fabric and skips what is already present
    logger.info(f'Installing / Ensuring other game files for Minecraft {version_id}')
    mll.install.install_minecraft_version(version_id, str(MINECRAFT_DIRECTORY))
    return version_id
