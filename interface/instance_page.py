import logging
import psutil
import os
import re
import threading

import requests.exceptions
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
    QPushButton, QVBoxLayout,
)

from .popups import AdvancedOptionsHandler

from pyqt_utils.animation import AnimationScrollDirection

from utils.mod_files_handler import ModUpdateTask, ModUpdateResult, move_mods_from_packedmc_to_minecraft
from utils.data_file_helper import Data, AdvancedArgumentsData, SingleInstanceData, DEFAULT_INSTANCE_NAME
from utils.file_paths import MINECRAFT_DIRECTORY, is_subdir_of_user_home, PACKEDMC_OPTIONS_FILES_DIRECTORY
from minecraft_api.minecraft_launcher_integration import save_options_file_of_last_used_instance, load_options_file_from_packedmc, write_instance_data_to_profiles_file, start_official_launcher, ProfilesFileNotFoundError, LauncherNotFoundError
from minecraft_api.minecraft import ALL_RELEASE_VERSIONS, ALL_SNAPSHOT_VERSIONS, get_installed_versions, LATEST_RELEASE
from minecraft_api.mod import get_mod_icon_path, InvalidModBaseUrl, ModNotExisting
from minecraft_api.auth import get_account, AuthError, AccountNotOwnMinecraft
from minecraft_api.launch import launch_instance, save_options_file_direct
from minecraft_api.launch.install import UnableToInstallVersion
from minecraft_api.fabric import VersionException

# Import the MainWindow for Type Checking
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from interface import MainWindow


logger = logging.getLogger(__name__)


class _LaunchProgressDialog(QDialog):
    def __init__(self, parent, on_offline_confirmation):
        super().__init__(parent)
        self._on_offline_confirmation = on_offline_confirmation
        self._finished = False

        self.setWindowTitle('Launching Minecraft')
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(360)

        self.status_label = QLabel('Preparing Minecraft...')
        self.status_label.setWordWrap(True)
        self.progress_bar = QProgressBar()

        self.offline_prompt = QLabel('You are offline. Do you want to launch Minecraft offline? \nThis means you won\'t be able to play multiplayer until you restart the game.')
        self.offline_prompt.setWordWrap(True)
        self.offline_prompt.hide()
        self.launch_offline_button = QPushButton('Launch offline')
        self.cancel_launch_button = QPushButton('Cancel launch')
        self.launch_offline_button.clicked.connect(lambda: self._respond_to_offline_confirmation(True))
        self.cancel_launch_button.clicked.connect(lambda: self._respond_to_offline_confirmation(False))
        self.launch_offline_button.hide()
        self.cancel_launch_button.hide()

        confirmation_buttons = QHBoxLayout()
        confirmation_buttons.addWidget(self.launch_offline_button)
        confirmation_buttons.addWidget(self.cancel_launch_button)

        self.content_layout = QVBoxLayout(self)
        self.content_layout.addWidget(self.status_label)
        self.content_layout.addWidget(self.progress_bar)
        self.content_layout.addWidget(self.offline_prompt)
        self.content_layout.addLayout(confirmation_buttons)

    def show_progress(self):
        self.adjustSize()
        parent_geometry = self.parentWidget().frameGeometry()
        self.move(parent_geometry.center() - self.rect().center())
        self.show()

    def set_status(self, status):
        self.status_label.setText(str(status))

    def set_max_progress(self, maximum):
        self.progress_bar.setMaximum(max(0, int(maximum)))

    def set_progress(self, progress):
        self.progress_bar.setValue(int(progress))

    def request_offline_confirmation(self):
        self.status_label.hide()
        self.progress_bar.hide()
        self.content_layout.removeWidget(self.status_label)
        self.content_layout.removeWidget(self.progress_bar)
        self.offline_prompt.show()
        self.launch_offline_button.show()
        self.cancel_launch_button.show()
        self.adjustSize()

    def _respond_to_offline_confirmation(self, confirmed):
        self.launch_offline_button.hide()
        self.cancel_launch_button.hide()
        self.offline_prompt.hide()
        self._on_offline_confirmation(confirmed)

    def finish(self):
        self._finished = True
        self.close()

    def closeEvent(self, event):
        if not self._finished:
            event.ignore()
            return
        super().closeEvent(event)


class _DirectLaunchTask(QObject):
    finished = pyqtSignal(object, bool)
    status_changed = pyqtSignal(object)
    maximum_changed = pyqtSignal(object)
    progress_changed = pyqtSignal(object)
    offline_confirmation_requested = pyqtSignal()

    def __init__(self, parent, on_finished):
        super().__init__(parent)
        self._on_finished = on_finished
        self._offline_confirmation_event = threading.Event()
        self._offline_confirmation_result = False
        self.progress_dialog = _LaunchProgressDialog(parent, self._resolve_offline_confirmation)
        self.status_changed.connect(self.progress_dialog.set_status)
        self.maximum_changed.connect(self.progress_dialog.set_max_progress)
        self.progress_changed.connect(self.progress_dialog.set_progress)
        self.offline_confirmation_requested.connect(self.progress_dialog.request_offline_confirmation)
        self.finished.connect(self._finish)

    def start(self, instance_name: str, actual_instance_data: SingleInstanceData):
        self.progress_dialog.show_progress()
        threading.Thread(
            target=self._launch,
            args=(instance_name, actual_instance_data),
            name=f'launch-{instance_name}',
            daemon=True,
        ).start()

    def _launch(self, instance_name: str, actual_instance_data: SingleInstanceData):
        error = None
        launched = False
        try:
            logger.info("Authenticating your account")
            account = get_account()
            logger.info(f"Starting instance: {instance_name}")
            process = launch_instance(
                actual_instance_data,
                account,
                confirm_offline_launch_function=self._confirm_offline_launch,
                installation_status_function=self.status_changed.emit,
                installation_max_progress_function=self.maximum_changed.emit,
                installation_progress_function=self.progress_changed.emit,
            )
            launched = process != 0
        except Exception as e:
            if not isinstance(e, (AccountNotOwnMinecraft, AuthError)):
                logger.error('Could not launch the game', exc_info=e)
            error = e

        self.finished.emit(error, launched)

    def _confirm_offline_launch(self):
        self._offline_confirmation_event.clear()
        self.offline_confirmation_requested.emit()
        self._offline_confirmation_event.wait()
        return self._offline_confirmation_result

    def _resolve_offline_confirmation(self, confirmed):
        self._offline_confirmation_result = confirmed
        self._offline_confirmation_event.set()

    def _finish(self, error: Exception | None, launched: bool):
        self.progress_dialog.finish()
        self._on_finished(error, launched)
        self.deleteLater()


def _cleanup_name(instance_name: str) -> str:
    # Remove special characters (e.g. ★ or any disallowed by the explorer like \ or ?)
    return re.sub(r'[^A-Za-z0-9 _.-]', '', instance_name).strip()


class InstancePageClass:
    def __init__(self, parent: MainWindow):
        self.parent: MainWindow = parent
        self.data: Data = parent.data

        # Create intern variables
        self.selected_instance_name = ''
        self.mod_update_task: ModUpdateTask | None = None  # The running mod download after pressing play (the reference keeps it alive)
        self.direct_launch_task: _DirectLaunchTask | None = None

        # Create the advanced options popup
        self.advanced_options_popup_handler = AdvancedOptionsHandler(parent)

        # Create the instance edit page
        parent.INSTANCES_BACK_BUTTON.clicked.connect(lambda: self.parent.show_page(0, animation_direction=AnimationScrollDirection.HORIZONTAL))
        parent.BROWSE_MINECRAFT_PATH_BUTTON.clicked.connect(self._browse_minecraft_path)
        parent.INSTANCE_NAME.textChanged.connect(self._changed_instance_name)
        parent.DELETE_INSTANCE_BUTTON.clicked.connect(self._delete_instance)
        parent.INSTANCE_TYPE_SELECTION.currentIndexChanged.connect(self._changed_instance_type)
        parent.INSTANCE_VERSION_SELECTION.currentIndexChanged.connect(self._changed_instance_version)
        parent.USE_STANDARD_OPTIONS.clicked.connect(self._changed_instance_use_default_options_file)
        parent.ADVANCED_SETTINGS_BUTTON.clicked.connect(lambda: self.advanced_options_popup_handler.open_popup(self.selected_instance_name))
        parent.RESET_MINECRAFT_PATH_BUTTON.clicked.connect(self._reset_minecraft_path)
        parent.INSTANCE_FAVOURITE_BUTTON.clicked.connect(self._toggle_favourite)

    def play_instance(self, instance_name: str):
        # The mods are downloaded in the background after pressing play, and the window stays usable meanwhile
        if self.mod_update_task is not None:
            QMessageBox.information(self.parent, 'Download in progress', 'PackedMC is still downloading the mods of an instance. \nPlease wait until the download is finished.')
            return
        if self.direct_launch_task is not None:
            QMessageBox.information(self.parent, 'Launch in progress', 'PackedMC is still preparing the game. \nPlease wait until the launch is finished.')
            return

        instance_name = _cleanup_name(instance_name)  # This is to remove ★ from the favourites

        actual_instance_data = self.data.instances[instance_name]

        # Check if the Minecraft Launcher is already running (only relevant for the official launcher)
        if not self.data.settings.launch_minecraft_direct:
            for proc in psutil.process_iter(['name', 'exe']):
                if proc.info['name'] and "Minecraft" in proc.info['name']:
                    QMessageBox.warning(self.parent, 'Could not play', f'Found "{proc.info['name']}" running. Please close the Minecraft Launcher and the open Minecraft Instances. \nOtherwise PackedMC can not launch the game correctly. \nIf you are unable to close the Launcher normally, try closing it via the Task Manager.')
                    return

        # Check if the minecraft directory is valid
        minecraft_directory = self.data.instances[instance_name].minecraft_directory
        if not is_subdir_of_user_home(minecraft_directory) or not os.path.isdir(minecraft_directory):
            QMessageBox.warning(self.parent, 'Could not play', f'A correct Minecraft directory could not be found. \nPlease use a directory that exists and is inside your home folder.')
            return

        # Save the actual options file from the minecraft directory. If needed: get the last one from the official launcher.
        last_played_instance = self.data.last_played_instance
        if self.data.settings.last_time_launched_directly:
            save_options_file_direct(last_played_instance, self.data.instances[last_played_instance], self.get_default_instance_name())
        else:
            save_options_file_of_last_used_instance(last_played_instance, self.data.instances[last_played_instance], self.get_default_instance_name())

        # Load the instance file from packedmc for the selected instance
        load_options_file_from_packedmc(instance_name, actual_instance_data, self.get_default_instance_name())

        # Set the last played instance
        self.data.last_played_instance = instance_name
        self.data.settings.last_time_launched_directly = self.data.settings.launch_minecraft_direct
        self.data.save()

        # Start the game, either directly or through the official launcher
        if self.data.settings.launch_minecraft_direct:
            # The mods have to be in place before the game starts
            self._update_mods(instance_name, actual_instance_data, minecraft_directory, direct_launch=True)
        else:
            self._launch_official(instance_name, actual_instance_data, minecraft_directory)

    def _launch_official(self, instance_name: str, actual_instance_data: SingleInstanceData, minecraft_directory: str):
        # Create a profile in the official Minecraft Launcher with the correct data and then start it
        try:
            write_instance_data_to_profiles_file(instance_name, actual_instance_data)
        except VersionException:
            logger.warning(f'Found no Fabric version for Minecraft {actual_instance_data.version}.')
            QMessageBox.warning(self.parent, 'Could not install Fabric', f'Found no Fabric version for Minecraft {actual_instance_data.version}.')
            return
        except requests.exceptions.ConnectionError:
            logger.warning(f'Could not download Fabric. Maybe you are offline?')
            QMessageBox.warning(self.parent, 'Could not install Fabric', f'Could not download Fabric. Maybe you are offline?')
            return
        except ProfilesFileNotFoundError:
            QMessageBox.warning(self.parent, 'Could not find profiles file', f'Could not find the Minecraft Launcher profiles file. \nProbably has the Minecraft Launcher never been started or is not even installed. \nConsider launching directly through PackedMC instead of the official launcher.')
            return

        try:
            start_official_launcher()
        except LauncherNotFoundError:
            QMessageBox.warning(self.parent, 'Could not find Minecraft Launcher', f'Could not find the Minecraft Launcher executable. \nProbably is the Minecraft Launcher not installed. \nConsider launching directly through PackedMC instead of the official launcher.')
            return

        self._update_mods(instance_name, actual_instance_data, minecraft_directory, direct_launch=False)

    def _update_mods(self, instance_name: str, actual_instance_data: SingleInstanceData, minecraft_directory: str, direct_launch: bool):
        """
        This function calls workers and updates the mods (if there are any). _finish_setup_for_playing is called when the mods are downloaded.
        """
        if actual_instance_data.type in ('Release', 'Snapshot'):
            if direct_launch:
                self._start_direct_launch(instance_name, actual_instance_data)
            else:
                # This means it is run through the official launcher
                self._close_packedmc_if_selected()
            return

        # Update and download the mods in the background. When this is finished, the rest of the work is done in "_finish_playing".
        # The values are stored now (using the task), because the instance can be edited while the mods are downloading.
        self.mod_update_task = ModUpdateTask(
            self.parent, instance_name, actual_instance_data.mods, actual_instance_data.version, actual_instance_data.type,
            on_finished=lambda result: self._final_setup_for_playing_with_mods(instance_name, actual_instance_data, minecraft_directory, result, direct_launch)
        )
        self.mod_update_task.start()

    def _final_setup_for_playing_with_mods(self, instance_name: str, actual_instance_data: SingleInstanceData, minecraft_directory: str, result: ModUpdateResult, direct_launch: bool):
        """ This is called when the mods are downloaded after pressing play. """
        self.mod_update_task = None

        # Move the mods to the minecraft folder
        move_mods_from_packedmc_to_minecraft(instance_name, minecraft_directory)

        if self.data.settings.show_mods_popup:
            self._show_mod_update_problems(actual_instance_data.type, actual_instance_data.version, result)

        if direct_launch:
            self._start_direct_launch(instance_name, actual_instance_data)
        else:
            # This means it is run through the official launcher
            self._close_packedmc_if_selected()

    def _start_direct_launch(self, instance_name: str, actual_instance_data: SingleInstanceData):
        # This does not need to close PackedMC, because _direct_launch_finished is called after the game is launched, which closes PackedMC if the setting is selected.
        self.direct_launch_task = _DirectLaunchTask(self.parent, self._direct_launch_finished)
        self.direct_launch_task.start(instance_name, actual_instance_data)

    def _direct_launch_finished(self, error: Exception | None, launched: bool):
        self.direct_launch_task = None

        if error is None:
            if not launched:
                logger.info("Launch canceled by the user.")
                return
            logger.info("Successfully started Minecraft")
            self._close_packedmc_if_selected()
            return

        if isinstance(error, AccountNotOwnMinecraft):
            QMessageBox.warning(self.parent, 'Could not play', 'This Microsoft account does not own Minecraft Java Edition.')
        elif isinstance(error, AuthError):
            QMessageBox.warning(self.parent, 'Could not play', str(error))
        elif isinstance(error, UnableToInstallVersion):
            QMessageBox.warning(self.parent, 'Could not play', 'Could not install the selected Minecraft version. Please check your internet connection and try again.')
        elif error is not None:
            QMessageBox.warning(self.parent, 'Could not play', f'Launching failed: {error}')

    def _show_mod_update_problems(self, instance_type: str, instance_version: str, result: ModUpdateResult):
        if not result.has_problems:
            return

        sections = []
        if result.not_found:
            sections.append(f'Could not find a file for the following mods for {instance_type} {instance_version}: \n - {"\n - ".join(result.not_found)}')
        if result.failed:
            failed_mods = "\n - ".join(f'{mod_name} ({reason})' for mod_name, reason in result.failed.items())
            sections.append(f'The following mods could not be updated. Files which already exist are kept and the update is tried again the next time you play: \n - {failed_mods}')
        text = '\n\n'.join(sections)

        if result.failed:
            QMessageBox.warning(self.parent, 'Could not update all mods', text)
        else:
            QMessageBox.information(self.parent, 'Could not find all mods', text)

    def _close_packedmc_if_selected(self):
        # Close PackedMC if the setting is selected
        if self.data.settings.close_packedmc:
            logger.info(f'Closing PackedMC')
            exit()

        # TODO: Optionally: Periodically save the options file until the game is closed if packedmc stays open.

    def create_instance(self, instance_name='New instance', is_default=False, edit_afterwards=True, instance_type='Release', instance_version='latest', minecraft_directory=str(MINECRAFT_DIRECTORY), advanced_arguments: AdvancedArgumentsData | None = None):
        instance_name = self.parent.make_name_unique(instance_name, list(self.data.instances.keys()))
        if advanced_arguments is None:
            advanced_arguments = AdvancedArgumentsData()

        # Set the data
        self.data.instances[instance_name] = SingleInstanceData(type=instance_type, version=instance_version, is_default=is_default, minecraft_directory=minecraft_directory, advanced_arguments=advanced_arguments)
        self.data.save()

        if edit_afterwards:
            self.edit_instance(instance_name)  # Show it in edit mode

    def edit_instance(self, instance_name: str, only_refresh_values=False):
        """ This function is executed to show the edit page and configure the values for the given instance. """
        instance_name = _cleanup_name(instance_name)

        parent = self.parent

        if not only_refresh_values:
            parent.show_page(1, animation_direction=AnimationScrollDirection.HORIZONTAL)

        # Set the values for the edit page
        self.selected_instance_name = instance_name
        instance_data = self.data.instances[instance_name]

        # Set the name without triggering the changed_instance_data function (which triggers on text change)
        parent.INSTANCE_NAME.blockSignals(True)
        parent.INSTANCE_NAME.setText(instance_name)
        parent.INSTANCE_NAME.setFocus()  # Prevent highlighting
        parent.INSTANCE_NAME.blockSignals(False)

        # Set the type
        parent.INSTANCE_TYPE_SELECTION.blockSignals(True)
        parent.INSTANCE_TYPE_SELECTION.setCurrentText(instance_data.type)
        parent.INSTANCE_TYPE_SELECTION.blockSignals(False)

        # Set the versions corresponding to the type
        all_versions = ['latest']
        if instance_data.type == 'Release' or instance_data.type == 'Fabric' or instance_data.type == 'Forge':
            all_versions.extend(ALL_RELEASE_VERSIONS)
        elif instance_data.type == 'Snapshot':
            all_versions.extend(ALL_SNAPSHOT_VERSIONS)
        elif instance_data.type == 'Other':
            all_versions = get_installed_versions(instance_data.minecraft_directory)

        parent.INSTANCE_VERSION_SELECTION.blockSignals(True)
        parent.INSTANCE_VERSION_SELECTION.clear()
        parent.INSTANCE_VERSION_SELECTION.addItems(all_versions)
        if instance_data.version in all_versions:
            parent.INSTANCE_VERSION_SELECTION.setCurrentText(instance_data.version)
        else:
            parent.INSTANCE_VERSION_SELECTION.setCurrentText('latest')
        parent.INSTANCE_VERSION_SELECTION.blockSignals(False)

        # Set the standard options button and the minecraft path
        parent.USE_STANDARD_OPTIONS.blockSignals(True)
        parent.USE_STANDARD_OPTIONS.setChecked(instance_data.use_default_options_file)
        parent.USE_STANDARD_OPTIONS.blockSignals(False)

        parent.MINECRAFT_DIRECTORY_PATH.setText(instance_data.minecraft_directory)

        # Set the toggle button
        if instance_data.is_favourite:
            parent.INSTANCE_FAVOURITE_BUTTON.setChecked(True)
        else:
            parent.INSTANCE_FAVOURITE_BUTTON.setChecked(False)

        # Enable or disable buttons, if we are using the default instance
        if instance_data.is_default:
            parent.DELETE_INSTANCE_BUTTON.setText('Reset')
            parent.INSTANCE_TYPE_SELECTION.setEnabled(False)
            parent.INSTANCE_VERSION_SELECTION.setEnabled(False)
            parent.USE_STANDARD_OPTIONS.setEnabled(False)
        else:
            parent.DELETE_INSTANCE_BUTTON.setText('Delete')
            parent.INSTANCE_TYPE_SELECTION.setEnabled(True)
            parent.INSTANCE_VERSION_SELECTION.setEnabled(True)
            parent.USE_STANDARD_OPTIONS.setEnabled(True)

        # Display the mods in their correct state
        mod_display_data = []
        for mod_name in sorted(self.data.mods.keys()):
            if instance_data.type in self.data.mods[mod_name].loaders:
                icon_file_path = ''
                try:
                    icon_file_path = get_mod_icon_path(self.data.mods[mod_name].url)
                except ModNotExisting:
                    pass
                except InvalidModBaseUrl:
                    pass
                except Exception as e:
                    logger.error('Uncaught exception when displaying mod', exc_info=e)

                # Add to the mods the name, the icon path and whether it is selected or not
                mod_display_data.append((
                    mod_name,
                    icon_file_path,
                    mod_name in instance_data.mods
                ))
        parent.INSTANCE_MODS_DISPLAY.set_values(mod_display_data)

    def mod_version_check_function(self, mod_name: str) -> bool:
        """ This function is used to check whether the given mod is compatible with the selected instance version. """
        instance_data = self.data.instances[self.selected_instance_name]
        instance_version = instance_data.version
        # Decode "latest" to the actual latest version
        if instance_version == "latest":
            instance_version = LATEST_RELEASE

        mod_data = self.data.mods[mod_name]

        return instance_version in mod_data.supported_versions

    def _changed_instance_name(self):
        # Get the old and the new instance name
        old_instance_name = self.selected_instance_name
        new_instance_name = _cleanup_name(self.parent.INSTANCE_NAME.text())

        # If the clean new name is empty then it means it was cleared, which is allowed since the user can rewrite the whole name.
        if new_instance_name == '':
            new_instance_name = 'Instance Name'

        # First get the data and only then make the name unique, to avoid mistakes when the name already exists, because of itself
        instance_data = self.data.instances.pop(old_instance_name)

        new_instance_name = self.parent.make_name_unique(new_instance_name, list(self.data.instances.keys()))

        self.data.instances[new_instance_name] = instance_data
        self.selected_instance_name = new_instance_name

        # Rename the last played instance if needed
        if self.data.last_played_instance == old_instance_name:
            self.data.last_played_instance = new_instance_name

        self.data.save()

        # Rename the options file in PackedMC if it exists and the name has changed
        if old_instance_name == new_instance_name:
            return

        old_options_file_path = PACKEDMC_OPTIONS_FILES_DIRECTORY / f'{old_instance_name}.txt'
        if os.path.exists(old_options_file_path):
            new_options_file_path = PACKEDMC_OPTIONS_FILES_DIRECTORY / f'{new_instance_name}.txt'
            os.rename(old_options_file_path, new_options_file_path)
            logger.info(f'Renaming options file at "{old_options_file_path}" to new name "{new_instance_name}.txt"')

    def _browse_minecraft_path(self):
        actual_path = self.data.instances[self.selected_instance_name].minecraft_directory

        new_path = QFileDialog.getExistingDirectory(self.parent, 'Select Minecraft Directory', actual_path).replace("/", "\\")

        # Allow only user data paths which actually exist
        if is_subdir_of_user_home(new_path) and os.path.exists(new_path):
            self.data.instances[self.selected_instance_name].minecraft_directory = str(new_path)
            self.data.save()
            self.parent.MINECRAFT_DIRECTORY_PATH.setText(new_path)  # Refresh the values

    def _reset_minecraft_path(self):
        reply = QMessageBox.question(self.parent, 'Confirm resetting path', f'''Do you want to reset the minecraft directory path to: \n{MINECRAFT_DIRECTORY} \n\n(Enter = Yes, Escape = No)''')

        if reply == 16384:  # Yes
            self.data.instances[self.selected_instance_name].minecraft_directory = str(MINECRAFT_DIRECTORY)
            self.data.save()
            self.edit_instance(self.selected_instance_name, True)

    def _delete_instance(self):
        selected_instance = self.selected_instance_name

        # If it is the standard instance then just reset it.
        if self.data.instances[selected_instance].is_default:
            reply = QMessageBox.question(self.parent, 'Confirm resetting', f'''This is the default instance, which can't be deleted. \nDo you really want to reset the instance "{selected_instance}" to its standard values? \n\n(Enter = Yes, Escape = No)''')

            if reply == 16384:  # Yes
                del self.data.instances[selected_instance]

                # Make a unique name here already, to be able to rename the options file
                new_instance_name = self.parent.make_name_unique(DEFAULT_INSTANCE_NAME, list(self.data.instances.keys()))

                if self.data.last_played_instance == selected_instance:
                    self.data.last_played_instance = new_instance_name
                self.data.save()

                # Rename the options file in PackedMC if it exists
                old_options_file_path = PACKEDMC_OPTIONS_FILES_DIRECTORY / f'{selected_instance}.txt'
                if os.path.exists(old_options_file_path):
                    new_options_file_path = PACKEDMC_OPTIONS_FILES_DIRECTORY / f'{new_instance_name}.txt'
                    os.rename(old_options_file_path, new_options_file_path)
                    logger.info(f'Renaming options file at "{old_options_file_path}" to new name "{new_instance_name}.txt"')

                # Create a default instance under the default name
                self.create_instance(new_instance_name, is_default=True)

            return

        # Otherwise just try to delete it
        reply = QMessageBox.question(self.parent, 'Confirm deletion', f'Do you really want to delete the instance "{selected_instance}"? \n\n(Enter = Yes, Escape = No)')

        if reply == 16384:  # Yes
            del self.data.instances[selected_instance]
            if self.data.last_played_instance == selected_instance:
                self.data.last_played_instance = self.get_default_instance_name()
            self.data.save()

            # Go to the instances page
            self.parent.show_page(0, animation_direction=AnimationScrollDirection.HORIZONTAL)

    def _changed_instance_type(self, _new_index: int):
        # Ask the user to confirm the type change
        old_type = self.data.instances[self.selected_instance_name].type
        new_type = self.parent.INSTANCE_TYPE_SELECTION.currentText()

        additional_message = ""
        if old_type == 'Fabric' or old_type == 'Forge':
            if new_type == 'Fabric' or new_type == 'Forge':
                additional_message = 'Incompatible mods will be deselected.'
            else:
                additional_message = 'All mods will be deselected.'

        reply = QMessageBox.question(self.parent, 'Confirm Instance Type change', f'Do you really want to change the type of this instance from {old_type} to {new_type}? \n{additional_message} \n\n(Enter = Yes, Escape = No)')

        if reply == 16384:  # Yes
            self.data.instances[self.selected_instance_name].type = new_type
            # Remove all mods incompatible with the selected type
            for mod_name in self.data.instances[self.selected_instance_name].mods.copy():  # Use a copy of the list
                if new_type not in self.data.mods[mod_name].loaders:
                    del self.data.instances[self.selected_instance_name].mods[mod_name]
            self.data.save()

            self.edit_instance(self.selected_instance_name, only_refresh_values=True)
        else:
            # Reset the type
            self.parent.INSTANCE_TYPE_SELECTION.blockSignals(True)
            self.parent.INSTANCE_TYPE_SELECTION.setCurrentText(old_type)
            self.parent.INSTANCE_TYPE_SELECTION.blockSignals(False)

    def _changed_instance_version(self, _new_index: int):
        version = self.parent.INSTANCE_VERSION_SELECTION.currentText()
        self.data.instances[self.selected_instance_name].version = version

        # Change the timestamp of all the mods for this instance, so they are downloaded again next time.
        for mod_name in self.data.instances[self.selected_instance_name].mods:
            mod_url, filename, last_checked = self.data.instances[self.selected_instance_name].mods[mod_name]
            self.data.instances[self.selected_instance_name].mods[mod_name] = (mod_url, filename, 0)
        self.data.save()

        self.parent.INSTANCE_MODS_DISPLAY.refresh_visible_fields()

    def _changed_instance_use_default_options_file(self, new_state: bool):
        self.data.instances[self.selected_instance_name].use_default_options_file = new_state
        self.data.save()

    def clicked_displayed_mod(self, mod_name: str, is_selected: bool):
        if is_selected:
            self.data.instances[self.selected_instance_name].mods[mod_name] = ('', '', 0)
        else:
            del self.data.instances[self.selected_instance_name].mods[mod_name]
        self.data.save()

    def get_default_instance_name(self) -> str:
        # Find the default instance name
        for instance_name in self.data.instances.keys():
            if self.data.instances[instance_name].is_default:
                return instance_name

        return ''

    def _toggle_favourite(self):
        self.data.instances[self.selected_instance_name].is_favourite = not self.data.instances[self.selected_instance_name].is_favourite
        self.data.save()
