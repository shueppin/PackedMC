import shlex
import subprocess
import sys

import minecraft_launcher_lib as mll

from utils.file_paths import MINECRAFT_DIRECTORY
from .install import ensure_installed


def _split_arguments(text: str) -> list[str]:
    parts = shlex.split(text, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in '"\'' else p for p in parts]


def launch_instance(instance_name: str, instance_data, account: dict) -> subprocess.Popen:
    """Drop-in replacement for write_instance_data_to_profiles_file + start_official_launcher."""
    version_id = ensure_installed(instance_data.type, instance_data.version)
    args = instance_data.advanced_arguments

    options = {
        "username": account["name"],
        "uuid": account["id"],
        "token": account["access_token"],
        "gameDirectory": instance_data.minecraft_directory,
        "launcherName": "PackedMC",
        "launcherVersion": "1.0",
        "jvmArguments": [
            f"-Xms{args.start_heap_size}G",
            f"-Xmx{args.max_heap_size}G",
            *_split_arguments(args.other_arguments),
        ],
    }

    command = mll.command.get_minecraft_command(version_id, str(MINECRAFT_DIRECTORY), options)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return subprocess.Popen(command, cwd=instance_data.minecraft_directory, creationflags=flags)
