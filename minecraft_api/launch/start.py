import hashlib
import shlex
import subprocess
import sys
import logging
import uuid

import minecraft_launcher_lib as mll

from utils.file_paths import MINECRAFT_DIRECTORY
from utils.packedmc_version import PACKEDMC_VERSION
from .install import ensure_installed
from utils.data_file_helper import SingleInstanceData

logger = logging.getLogger(__name__)


def _split_arguments(text: str) -> list[str]:
    parts = shlex.split(text, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in '"\'' else p for p in parts]


def _offline_uuid(username: str) -> str:
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))


def launch_instance(instance_data: SingleInstanceData, account: dict,
                    confirm_offline_launch_function=lambda: True,
                    installation_status_function=lambda status: logger.info(status),
                    installation_max_progress_function=lambda max_progress: None,
                    installation_progress_function=lambda progress: None
                    ) -> subprocess.Popen | int:
    """
    This function launches a Minecraft instance with the given instance data and account information.
    """
    version_id = ensure_installed(instance_data.type, instance_data.version, installation_status_function, installation_max_progress_function, installation_progress_function)
    args = instance_data.advanced_arguments

    offline = account.get("offline", False)
    options = {
        "username": account["name"],
        "uuid": _offline_uuid(account["name"]) if offline else account["id"],
        "token": "" if offline else account["access_token"],
        "gameDirectory": instance_data.minecraft_directory,
        "launcherName": "PackedMC",
        "launcherVersion": PACKEDMC_VERSION,
        "jvmArguments": [
            f"-Xms{args.start_heap_size}G",
            f"-Xmx{args.max_heap_size}G",
            *_split_arguments(args.other_arguments),
        ],
    }
    if offline:
        if confirm_offline_launch_function():
            options["disableMultiplayer"] = True
        else:
            return 0

    logger.info("Starting Minecraft")
    command = mll.command.get_minecraft_command(version_id, str(MINECRAFT_DIRECTORY), options)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return subprocess.Popen(command, cwd=instance_data.minecraft_directory, creationflags=flags)
