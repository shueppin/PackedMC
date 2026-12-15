import shlex
import subprocess
import sys
import logging

import minecraft_launcher_lib as mll

from utils.file_paths import MINECRAFT_DIRECTORY
from utils.packedmc_version import PACKEDMC_VERSION
from .install import ensure_installed
from utils.data_file_helper import SingleInstanceData

logger = logging.getLogger(__name__)


def _split_arguments(text: str) -> list[str]:
    parts = shlex.split(text, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in '"\'' else p for p in parts]


def launch_instance(instance_data: SingleInstanceData, account: dict) -> subprocess.Popen:
    """
    This function launches a Minecraft instance with the given instance data and account information.
    """
    version_id = ensure_installed(instance_data.type, instance_data.version)
    args = instance_data.advanced_arguments

    options = {
        "username": account["name"],
        "uuid": account["id"],
        "token": account["access_token"],
        "gameDirectory": instance_data.minecraft_directory,
        "launcherName": "PackedMC",
        "launcherVersion": PACKEDMC_VERSION,
        "jvmArguments": [
            f"-Xms{args.start_heap_size}G",
            f"-Xmx{args.max_heap_size}G",
            *_split_arguments(args.other_arguments),
        ],
    }

    logger.info("Launching Minecraft instance...")
    command = mll.command.get_minecraft_command(version_id, str(MINECRAFT_DIRECTORY), options)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return subprocess.Popen(command, cwd=instance_data.minecraft_directory, creationflags=flags)
