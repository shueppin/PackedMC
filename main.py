import sys
import logging
import subprocess
import os
from pathlib import Path
import traceback
from datetime import datetime
import ctypes
import time

# This is a fix to allow this project to use relative imports when run via a portable python instance
sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils.file_paths import UPDATER_FILE_PATH, ICONS_FILE_PATH
from utils.packedmc_version import determine_actual_packedmc_version


# TODO: Change the whole mods file system, to have less duplicate files
# TODO: Allow manual mod file adding: Instead of using a link for the mod, we add a file (via the explorer). Then we specify the version (using checkboxes) and the loader.
# TODO: Add modpack support
# TODO: Add Forge support
# TODO: Download and enable mod dependencies after showing a popup
# TODO: Allow to repair the java runtime (by uninstalling it and downloading it again on next launch)
# TODO: Add skin renderer


logging.basicConfig(format="%(levelname)s %(name)s: %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)


PROJECT_ROOT = Path(__file__).resolve().parent
CRASH_FILE_PATH = PROJECT_ROOT / "crash.log"
REQUIREMENTS_FILE_PATH = PROJECT_ROOT / "requirements.txt"
REQUIREMENTS_UPDATER_PATH = PROJECT_ROOT / "update_requirements.cmd"


'''
Configure error handling
'''


# Error Handling, so pyqt does not silently fail in the background
def excepthook(exc_type, exc_value, exc_tb):
    # Get the exception
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    logging.critical("Unhandled exception:\n%s", msg)

    # Save it to a file
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(CRASH_FILE_PATH, "a", encoding="utf-8") as f:
        f.write(f"\n\n[{timestamp}]\n{msg}\n")

    # Display a popup using the native Window
    ctypes.windll.user32.MessageBoxW(
        0,
        f"An unexpected error occurred in PackedMC. \n\nYou can find more details in \n{CRASH_FILE_PATH.resolve()} \n\nIf this error persists, you can report it under \nhttps://github.com/shueppin/PackedMC/issues \n\nClick in this window and press Ctrl+C to copy this message to clipboard.",
        "Error",
        0x10  # MB_ICONERROR
    )


sys.excepthook = excepthook


'''
Determine the actual PackedMC version (and store it in PACKEDMC_VERSION in utils.packedmc_version)
This needs to run before the updater, so there can't be a version mismatch if the updater were to run extremely fast
'''
determine_actual_packedmc_version()


'''
Run the updater in the background
'''


# Launch updater in background
def launch_background(script_path, args=None):
    script_path = Path(script_path)
    cmd = [sys.executable, str(script_path)]
    if args:
        cmd += list(args)

    subprocess.Popen(  # Take the output to the main console
        cmd,
        start_new_session=True,  # mostly helps on Unix/POSIX
    )


launch_background(UPDATER_FILE_PATH)


'''
Check the requirements.txt file for missing dependencies
'''


def run_requirements_updater(updated_libraries: str):
    # Wait shortly to let the updater finish, so that the requirements.txt file is up to date
    logging.warning("Updating requirements in the background. Please wait...")
    time.sleep(3)
    arguments = subprocess.list2cmdline(
        [sys.executable, str(REQUIREMENTS_FILE_PATH), updated_libraries]
    )
    os.startfile(
        str(REQUIREMENTS_UPDATER_PATH),
        arguments=arguments,
        cwd=str(PROJECT_ROOT),
        show_cmd=1,
    )


from importlib.metadata import PackageNotFoundError, version

try:
    # noinspection unused-imports
    from packaging.requirements import Requirement
except ImportError as e:
    # We can ignore that Requirement is now undefined, because we will exit the program anyway
    run_requirements_updater("packaging (and potentially more libraries)")
    exit(1)


def check_requirements():
    problems = []

    with open(REQUIREMENTS_FILE_PATH, encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()

            # Simple requirements.txt format; ignores blank lines and comments.
            if not line or line.startswith("#") or line.startswith("-"):
                continue

            req = Requirement(line)

            if req.marker and not req.marker.evaluate():
                continue

            try:
                installed = version(req.name)
            except PackageNotFoundError:
                problems.append(req.name)
                continue

            if req.specifier and installed not in req.specifier:
                problems.append(f"{req.name} ({req.specifier})")

    return problems


requirement_problems = check_requirements()
if requirement_problems:
    run_requirements_updater(", ".join(requirement_problems))
    exit(1)
elif Requirement is not None:
    logger.info("All applicable requirements are satisfied.")


'''
Initialize the application
'''

# Only import the MainWindow after the excepthook is set and the updater is launched, so that it can catch and fix any errors in the MainWindow
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from interface import MainWindow


app = QApplication(sys.argv)
icon_path = str((ICONS_FILE_PATH / 'logo.png').resolve())
app.setWindowIcon(QIcon(icon_path))
window = MainWindow(app)
window.show()
window.INSTANCES_PAGE.rebuild_grid()
sys.exit(app.exec())
