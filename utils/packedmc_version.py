import json
import logging

from .file_paths import VERSION_HISTORY


logger = logging.getLogger(__name__)

PACKEDMC_VERSION = "unknown"


def determine_actual_packedmc_version():
    """
    Determines the current version of PackedMC by reading the version history file.
    This function should only be called once during the startup of the application to set the global PACKEDMC_VERSION variable.
    Sets PACKEDMC_VERSION to the version found in the file, or leaves it as "unknown" if the file is not found or cannot be read.
    """
    global PACKEDMC_VERSION

    try:
        with open(VERSION_HISTORY, "r", encoding="utf-8") as f:
            all_packedmc_versions = json.load(f)

            if "dev" in all_packedmc_versions:
                PACKEDMC_VERSION = "dev"
            else:
                # Sort version in format "vX.Y.Z" based on their numeric parts (by removing the leading 'v' and splitting by '.')
                PACKEDMC_VERSION = max(all_packedmc_versions, key=lambda version: tuple(int(part) for part in version[1:].split('.')))

    except FileNotFoundError:
        logger.warning(f"Version history file not found: {VERSION_HISTORY}")
    except json.JSONDecodeError:
        logger.warning(f"Error decoding JSON from version history file: {VERSION_HISTORY}")
