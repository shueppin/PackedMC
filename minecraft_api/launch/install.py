import logging

import minecraft_launcher_lib as mll
import requests.exceptions

from utils.file_paths import MINECRAFT_DIRECTORY
from minecraft_api.minecraft import ALL_RELEASE_VERSIONS
from minecraft_api.fabric import install_fabric_version, find_installed_fabric_version

logger = logging.getLogger(__name__)


class UnableToInstallVersion(Exception):
    """Raised when a version could not be installed."""


def _has_runtime_for_failed_install(error: requests.exceptions.ConnectionError) -> bool:
    """
    This checks if the ConnectionError was raised during a runtime download and if the runtime is already installed.
    If it was raised before, it returns False, meaning an error should be raised.
    """
    traceback = error.__traceback__
    while traceback:
        frame = traceback.tb_frame
        if frame.f_code.co_name == "install_jvm_runtime":
            runtime_version = frame.f_locals.get("jvm_version")
            return bool(
                runtime_version
                and mll.runtime.get_executable_path(runtime_version, str(MINECRAFT_DIRECTORY))
            )
        traceback = traceback.tb_next

    logger.error("The ConnectionError was not raised during a runtime download. If this happens, important files are not downloaded.")
    return False


def ensure_installed(instance_type: str, version: str,
                     status_function=lambda status: logger.info(status),
                     max_progress_function=lambda max_progress: None,
                     progress_function=lambda progress: None
                     ) -> str:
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
    callback = {"setStatus": status_function, "setMax": max_progress_function, "setProgress": progress_function}
    try:
        mll.install.install_minecraft_version(version_id, str(MINECRAFT_DIRECTORY), callback=callback)
    except requests.exceptions.ConnectionError as error:
        if not _has_runtime_for_failed_install(error):
            raise UnableToInstallVersion
        logger.warning("Could not download the Java runtime; using the already-installed runtime.")

    return version_id
