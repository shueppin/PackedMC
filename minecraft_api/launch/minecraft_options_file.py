import logging
import os
import shutil

from utils.file_paths import PACKEDMC_OPTIONS_FILES_DIRECTORY

logger = logging.getLogger(__name__)


def save_options_file_direct(last_played_instance_name: str, last_played_instance_data, default_instance_name: str):
    """
    Direct-launch version of save_options_file_of_last_used_instance.
    The official version asks the launcher's profiles file which profile was played last,
    which is meaningless when the official launcher is not used.
    """
    name = default_instance_name if last_played_instance_data.use_default_options_file else last_played_instance_name
    output_file_path = PACKEDMC_OPTIONS_FILES_DIRECTORY / f'{name}.txt'
    minecraft_options_file_path = os.path.join(last_played_instance_data.minecraft_directory, 'options.txt')

    try:
        shutil.copy2(minecraft_options_file_path, output_file_path)
        logger.info(f'Stored previous (direct launch) options file from "{minecraft_options_file_path}" under "{output_file_path}"')
    except FileNotFoundError:
        logger.warning(f'Options file not found at {minecraft_options_file_path}')
