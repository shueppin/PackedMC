import logging
import os
import threading
import shutil
from datetime import datetime
import subprocess

from PyQt6 import uic
from PyQt6.QtWidgets import QMainWindow, QPushButton, QVBoxLayout, QMessageBox
from qt_material import apply_stylesheet, list_themes, get_theme, opacity

from repair import SITECUSTOMIZE_PATH
from .type_hinting import MainWindowElements
from .popups import ImportProfilesHandler
from .mod_page import ModPageClass
from .instance_page import InstancePageClass

from pyqt_utils.scrollable_grid import FieldType, ScrollableGrid, InstanceFieldHelper, ModFieldHelper, DEFAULT_NO_TAGS_NAME
from pyqt_utils.scrollarea_buttons import create_buttons_in_scroll_area
from pyqt_utils.animation import animate_transition, AnimationScrollDirection

from utils.mod_files_handler import update_mod_files
from utils.data_file_helper import DEFAULT_INSTANCE_NAME, Data
from utils.file_paths import INTERFACE_FILE_PATH, CUSTOM_STYLESHEET_FILE_PATH, DATA_FILE_PATH, PACKEDMC_OPTIONS_FILES_DIRECTORY, BACKUP_DIRECTORY, VERSION_HISTORY, MAIN_DIRECTORY
from utils.packedmc_version import PACKEDMC_VERSION
from minecraft_api.minecraft_launcher_integration import save_options_file_of_last_used_instance
from minecraft_api.mod import get_mod_icon_path, InvalidModBaseUrl, ModNotExisting


logger = logging.getLogger(__name__)


WINDOW_SCALE_MODIFIER = 3
STYLE_THEMES = {  # Manually selected themes. First entry is light mode, second entry dark mode.
    "amber": ["light_amber.xml", "dark_amber.xml"],
    "blue": ["light_blue.xml", "dark_blue.xml"],
    "cyan": ["light_cyan_500.xml", "dark_cyan.xml"],
    "green": ["light_lightgreen_500.xml", "dark_lightgreen.xml"],
    "pink": ["light_pink.xml", "dark_pink.xml"],
    "purple": ["light_purple.xml", "dark_purple.xml"],
    "red": ["light_red_500.xml", "dark_red.xml"],
    "teal": ["light_teal.xml", "dark_teal.xml"]
}


# Ensure correct directories exist
os.makedirs(PACKEDMC_OPTIONS_FILES_DIRECTORY, exist_ok=True)  # creates all missing parents; no error if exists


class MainWindow(QMainWindow, MainWindowElements):
    def __init__(self, application):
        super().__init__()
        uic.loadUi(INTERFACE_FILE_PATH, self)  # Load UI
        self.setWindowTitle("PackedMC")

        # Define variables which are mainly needed in this file
        self.data = Data(DATA_FILE_PATH)  # Initialize using Default Data as base
        self.application = application
        self.possible_stylesheet_file_names = list_themes()
        self.selected_data_backup = ""

        # Create the pages and popups from their respective classes
        self.mods_page_class = ModPageClass(self)
        self.instance_page_class = InstancePageClass(self)

        self.import_profiles_popup_handler = ImportProfilesHandler(self)

        # "Collect" the functions and values for the clickable fields inside the scrollable grids
        InstanceFieldHelper.play_function = self.instance_page_class.play_instance
        InstanceFieldHelper.edit_function = self.instance_page_class.edit_instance
        InstanceFieldHelper.create_new_function = self.instance_page_class.create_instance
        InstanceFieldHelper.import_profiles_function = self.import_profiles_popup_handler.open_popup

        ModFieldHelper.edit_function = self.mods_page_class.edit_mod
        ModFieldHelper.create_new_function = self.mods_page_class.create_mod
        ModFieldHelper.display_function = self.instance_page_class.clicked_displayed_mod
        ModFieldHelper.available_tags = self.data.tags
        # The following returns true if either wanted tag is in mod's tags, or we want mods without tags and the mod has no tags.
        ModFieldHelper.tag_check_function = lambda name, tag: (tag in self.data.mods[name].tags) or (tag == DEFAULT_NO_TAGS_NAME and not self.data.mods[name].tags)
        ModFieldHelper.version_check_function = self.instance_page_class.mod_version_check_function

        # Bind the page selection buttons
        self.INSTANCES_PAGE_BUTTON.pressed.connect(lambda: self._page_selection_button_on_press(self.INSTANCES_PAGE_BUTTON, 0))
        self.INSTANCES_PAGE_BUTTON.released.connect(lambda: self._page_selection_button_on_release(self.INSTANCES_PAGE_BUTTON))
        self.MODS_PAGE_BUTTON.pressed.connect(lambda: self._page_selection_button_on_press(self.MODS_PAGE_BUTTON, 2))
        self.MODS_PAGE_BUTTON.released.connect(lambda: self._page_selection_button_on_release(self.MODS_PAGE_BUTTON))
        self.SETTINGS_PAGE_BUTTON.pressed.connect(lambda: self._page_selection_button_on_press(self.SETTINGS_PAGE_BUTTON, 4))
        self.SETTINGS_PAGE_BUTTON.released.connect(lambda: self._page_selection_button_on_release(self.SETTINGS_PAGE_BUTTON))

        # Create the scrollable grid for the instance selection and insert it where the placeholder was
        self.INSTANCES_PAGE = ScrollableGrid(FieldType.INSTANCES)
        index = self.PAGE_CONTAINER.indexOf(self.INSTANCES_PAGE_PLACEHOLDER)
        self.PAGE_CONTAINER.removeWidget(self.INSTANCES_PAGE_PLACEHOLDER)  # remove placeholder
        self.PAGE_CONTAINER.insertWidget(index, self.INSTANCES_PAGE)  # insert new page at same position
        self.INSTANCES_PAGE_PLACEHOLDER.deleteLater()  # Cleanup

        # Create the scrollable grid for the mod selection and insert it where the placeholder was
        self.MODS_PAGE = ScrollableGrid(FieldType.MODS_EDITABLE)
        index = self.PAGE_CONTAINER.indexOf(self.MODS_PAGE_PLACEHOLDER)
        self.PAGE_CONTAINER.removeWidget(self.MODS_PAGE_PLACEHOLDER)  # remove placeholder
        self.PAGE_CONTAINER.insertWidget(index, self.MODS_PAGE)  # insert new page at same position
        self.MODS_PAGE_PLACEHOLDER.deleteLater()  # Cleanup

        # Add a layout to the Instances Mod Container in the instances and add the scrollable grid to it
        layout = QVBoxLayout(self.INSTANCE_MODS_DISPLAY_CONTAINER)
        layout.setContentsMargins(0, 0, 0, 0)  # Remove padding around edges
        layout.setSpacing(0)  # Remove spacing between items
        self.INSTANCE_MODS_DISPLAY = ScrollableGrid(FieldType.MODS_DISPLAYED)
        layout.addWidget(self.INSTANCE_MODS_DISPLAY)
        self.INSTANCE_MODS_DISPLAY_CONTAINER.setLayout(layout)

        # If there are no instances, create the default one
        if not self.data.instances:
            self.instance_page_class.create_instance(DEFAULT_INSTANCE_NAME, is_default=True, edit_afterwards=False)
            self.data.last_played_instance = DEFAULT_INSTANCE_NAME
            self.data.save()

        # Buttons for settings page
        self._create_color_buttons()
        self.SWITCH_SECONDARY_COLOR.setChecked(self.data.settings.invert_secondary)
        self.SWITCH_SECONDARY_COLOR.clicked.connect(lambda button_state: self.apply_stylesheet(invert_secondary=button_state))
        self.SCALE_SELECTION.setValue(self.data.settings.scale + WINDOW_SCALE_MODIFIER)
        self.SCALE_SELECTION.valueChanged.connect(self._style_scale_changed)
        self.CLOSE_PACKEDMC_BUTTON.setChecked(self.data.settings.close_packedmc)
        self.CLOSE_PACKEDMC_BUTTON.clicked.connect(self.close_packedmc_button_clicked)
        self.SHOW_MODS_POPUP.setChecked(self.data.settings.show_mods_popup)
        self.SHOW_MODS_POPUP.clicked.connect(self.show_mods_popup_button_clicked)
        self.USE_DARK_THEME.setChecked(self.data.settings.use_dark_theme)
        self.USE_DARK_THEME.clicked.connect(lambda button_state: self.apply_stylesheet(use_dark_theme=button_state))
        self.RESTORE_BACKUP_BUTTON.clicked.connect(self.restore_backup)
        self.DELETE_BACKUP_BUTTON.clicked.connect(self.delete_backup)
        self.CREATE_BACKUP_BUTTON.clicked.connect(self.create_backup)
        self.OPEN_PACKEDMC_DIRECTORY.clicked.connect(lambda: subprocess.Popen(f'explorer "{MAIN_DIRECTORY}"'))
        self.SHOW_CONSOLE_BUTTON.clicked.connect(self.show_console)
        self.MINECRAFT_LAUNCH_TYPE_SELECTION.currentIndexChanged.connect(self.changed_minecraft_launch_type)
        # TODO: Add a logout button to the settings page, which removes the access token and username

        self.PACKEDMC_VERSION.setText(f"PackedMC Version: {PACKEDMC_VERSION}")

        # Show the initial page instantly and refresh whole window again
        self.show_page(0, show_instantly=True)

        self._style_scale_changed(self.data.settings.scale + WINDOW_SCALE_MODIFIER)  # Use this to also resize the fields

        self.INSTANCES_PAGE.rebuild_grid()

        # Save the actual options file from the minecraft directory
        last_played_instance = self.data.last_played_instance
        save_options_file_of_last_used_instance(last_played_instance, self.data.instances[last_played_instance], self.instance_page_class.get_default_instance_name())

        # Update the mods of the last played instance in a thread
        instance_mods = self.data.instances[last_played_instance].mods
        instance_version = self.data.instances[last_played_instance].version
        instance_type = self.data.instances[last_played_instance].type
        mod_update_thread = threading.Thread(target=update_mod_files, args=(self, last_played_instance, instance_mods, instance_version, instance_type), daemon=True)
        mod_update_thread.start()

        # Disable the forge option for instance type.
        # TODO: Remove, when forge support is added
        item = self.INSTANCE_TYPE_SELECTION.model().item(3)
        item.setEnabled(False)

    '''
    Main Page
    '''
    # Press function for the page selection button
    def _page_selection_button_on_press(self, clicked_button: QPushButton, new_page_index: int):
        old_index = self.PAGE_CONTAINER.currentIndex()

        # Set the old button. Page 1 is the instance edit page and page 3 is the mod edit page, thus they have the same selection button.
        if old_index == 0 or old_index == 1:
            old_button = self.INSTANCES_PAGE_BUTTON
        elif old_index == 2 or old_index == 3:
            old_button = self.MODS_PAGE_BUTTON
        elif old_index == 4:
            old_button = self.SETTINGS_PAGE_BUTTON
        else:
            return

        # Set the animation direction. Different "types" are changed vertically (using selection button) but the edit windows are changed horizontally
        if old_index == 0 and new_page_index == 1:
            animation_direction = AnimationScrollDirection.HORIZONTAL
        elif old_index == 1 and new_page_index == 0:
            animation_direction = AnimationScrollDirection.HORIZONTAL
        elif old_index == 2 and new_page_index == 3:
            animation_direction = AnimationScrollDirection.HORIZONTAL
        elif old_index == 3 and new_page_index == 2:
            animation_direction = AnimationScrollDirection.HORIZONTAL
        else:
            animation_direction = AnimationScrollDirection.VERTICAL

        # Check whether the page container is still animating, and if so exit the function
        if hasattr(self.PAGE_CONTAINER, 'is_animating'):
            if self.PAGE_CONTAINER.is_animating:
                return

        # Uncheck the old button
        old_button.setChecked(False)
        old_button.selected = False

        # Check the new button
        clicked_button.setChecked(True)
        clicked_button.selected = True

        self.show_page(new_page_index, animation_direction)

    # Release function for the selection button
    @staticmethod
    def _page_selection_button_on_release(clicked_button: QPushButton):
        # Test if the released button is selected. If it is then just check it again and if it isn't then uncheck it
        if hasattr(clicked_button, 'selected'):
            if clicked_button.selected:
                clicked_button.setChecked(True)
                return

        # Else:
        clicked_button.setChecked(False)

    def show_page(self, page_index: int, animation_direction: AnimationScrollDirection = AnimationScrollDirection.VERTICAL, show_instantly=False):
        # We don't care whether the page is still animating, because it doesn't matter if we execute the page function anyway.
        if show_instantly:
            animate_transition(self, self.PAGE_CONTAINER, page_index, animation_direction=animation_direction, animation_duration=0)
        else:
            animate_transition(self, self.PAGE_CONTAINER, page_index, animation_direction=animation_direction)

        # Functions to execute when a specific page is shown
        if page_index == 0:  # Instances page
            # Separately sort favourites and normal instances
            favourite_instances = []
            normal_instances = []
            for instance in sorted(self.data.instances.keys(), key=lambda x: x.lower()):
                if self.data.instances[instance].is_favourite:
                    favourite_instances.append(f"★ {instance}")
                else:
                    normal_instances.append(instance)
            self.INSTANCES_PAGE.set_values(favourite_instances + normal_instances)

        elif page_index == 2:  # Mods page
            # Display mods with images
            mod_page_values = []
            for mod_name in sorted(self.data.mods.keys(), key=lambda x: x.lower()):
                icon_file_path = ''
                try:
                    icon_file_path = get_mod_icon_path(self.data.mods[mod_name].url)
                except ModNotExisting:
                    pass
                except InvalidModBaseUrl:
                    pass
                mod_page_values.append((mod_name, icon_file_path))  # It is important to add these as a tuple

            self.MODS_PAGE.set_values(mod_page_values)

        elif page_index == 4:  # Settings page
            self._display_available_data_backups()
            self._update_show_console_button()
            self.MINECRAFT_LAUNCH_TYPE_SELECTION.setCurrentIndex(0 if self.data.settings.launch_minecraft_direct else 1)

    '''
    Settings Page
    '''
    def _create_color_buttons(self):
        """ Executing this function will also apply the stylesheet """
        all_theme_names = [theme_name.capitalize() for theme_name in STYLE_THEMES.keys()]
        selected_theme = self.data.settings.theme.capitalize()

        create_buttons_in_scroll_area(self.STYLES_SELECTION_LIST, all_theme_names, selected_theme, (lambda _button, theme_name: self.apply_stylesheet(theme_name=theme_name.lower())))

    def _style_scale_changed(self, scale_value: int):
        # We subtract the default scale, so we can use values between 1 and 5 in the UI
        self.apply_stylesheet(density_scale=scale_value - WINDOW_SCALE_MODIFIER)

        # Change grid size
        self.INSTANCES_PAGE.set_size(100 + 50 * scale_value, 60 + 20 * scale_value)
        self.INSTANCES_PAGE.set_spacing(vertical_spacing=10 * scale_value)

        self.INSTANCE_MODS_DISPLAY.set_size(70 + 50 * scale_value, 60 + 20 * scale_value)
        self.INSTANCE_MODS_DISPLAY.set_spacing(vertical_spacing=10 * scale_value)

        self.MODS_PAGE.set_size(70 + 50 * scale_value, 60 + 20 * scale_value)
        self.MODS_PAGE.set_spacing(vertical_spacing=10 * scale_value)

    def _display_available_data_backups(self):
        self.selected_data_backup = ""

        backup_names = []
        filename: str
        for filename in sorted(os.listdir(BACKUP_DIRECTORY), reverse=True):
            name = filename.removesuffix(".json").replace("_", " ")
            if "before" in name:
                name += " (automatic)"
            backup_names.append(name)

        create_buttons_in_scroll_area(self.DATA_BACKUP_LIST, backup_names, "", self._selected_data_backup)

        self.RESTORE_BACKUP_BUTTON.setDisabled(True)
        self.DELETE_BACKUP_BUTTON.setDisabled(True)

    def _selected_data_backup(self, _button, button_name: str):
        self.selected_data_backup = button_name

        # Enable the buttons since now a backup is selected
        self.RESTORE_BACKUP_BUTTON.setDisabled(False)
        self.DELETE_BACKUP_BUTTON.setDisabled(False)

    def create_backup(self):
        new_backup_filename = "data_from_" + datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".json"
        new_backup_path = BACKUP_DIRECTORY / new_backup_filename
        shutil.copy2(DATA_FILE_PATH, new_backup_path)

        # Refresh the table
        self._display_available_data_backups()

    def restore_backup(self):
        reply = QMessageBox.question(self, 'Confirm restoring backup', f'''Do you want to restore the backup of the data? \nYour actual data will be lost and completely replaced with the backup: \n{self.selected_data_backup} \n\n(Enter = Yes, Escape = No)''')

        if reply == 16384:  # Yes
            backup_filename = self.selected_data_backup.removesuffix(" (automatic)").strip().replace(" ", "_") + ".json"
            shutil.copy2(BACKUP_DIRECTORY / backup_filename, DATA_FILE_PATH)

        self._display_available_data_backups()
        self.data.load()  # Reload the data
        self._create_color_buttons()  # Reload the appearance

    def delete_backup(self):
        reply = QMessageBox.question(self, 'Confirm deleting backup', f'''Do you want to DELETE the backup of the data: \n{self.selected_data_backup} \n\n(Enter = Yes, Escape = No)''')

        if reply == 16384:  # Yes
            backup_filename = self.selected_data_backup.removesuffix(" (automatic)").strip().replace(" ", "_") + ".json"
            os.remove(BACKUP_DIRECTORY / backup_filename)

        self._display_available_data_backups()

    def _update_show_console_button(self):
        if not SITECUSTOMIZE_PATH.exists():
            self.SHOW_CONSOLE_BUTTON.setDisabled(True)
            self.SHOW_CONSOLE_BUTTON.setChecked(True)
            return

        with open(SITECUSTOMIZE_PATH, 'r') as f:
            content = f.read()

        if "SHOW_CONSOLE = True" in content:
            self.SHOW_CONSOLE_BUTTON.setDisabled(False)
            self.SHOW_CONSOLE_BUTTON.setChecked(True)
        elif "SHOW_CONSOLE = False" in content:
            self.SHOW_CONSOLE_BUTTON.setDisabled(False)
            self.SHOW_CONSOLE_BUTTON.setChecked(False)
        else:
            logger.warning(f"Couldn't set value for SHOW_CONSOLE_BUTTON. {SITECUSTOMIZE_PATH.resolve()} doesn't contain the necessary settings.")
            self.SHOW_CONSOLE_BUTTON.setDisabled(True)
            self.SHOW_CONSOLE_BUTTON.setChecked(True)

    def show_console(self):
        if SITECUSTOMIZE_PATH.exists():
            with open(SITECUSTOMIZE_PATH, 'r') as f:
                content = f.read()

            if "SHOW_CONSOLE = True" in content:
                new_content = content.replace("SHOW_CONSOLE = True", "SHOW_CONSOLE = False")
            elif "SHOW_CONSOLE = False" in content:
                new_content = content.replace("SHOW_CONSOLE = False", "SHOW_CONSOLE = True")
            else:
                logger.warning(f"Couldn't toggle console. {SITECUSTOMIZE_PATH.resolve()} doesn't contain the necessary settings.")
                new_content = content

            with open(SITECUSTOMIZE_PATH, 'w') as f:
                f.write(new_content)

            self._update_show_console_button()

    def changed_minecraft_launch_type(self, index: int):
        if index == 0:
            self.data.settings.launch_minecraft_direct = True
        elif index == 1:
            self.data.settings.launch_minecraft_direct = False
        else:
            logger.warning(f"Unknown index for minecraft launch type selection: {index}")
            return
        self.data.save()

    '''
    General functions
    '''
    def apply_stylesheet(self, *args, theme_name='', use_dark_theme: bool | None = None, invert_secondary: bool | None = None, density_scale: int | None = None):
        """
        Add a custom stylesheet based on qt_material.
        Pass any changes as kwargs. Any empty fields will just use the old values from self.data.
        """
        # Show a warning if used any args
        if len(args) > 0:
            logger.warning(f"Called apply_stylesheet with arguments, which will be ignored. Use the dedicated kwargs for changes. Ignored args: {args}")

        # Use the default options
        if theme_name == '':
            theme_name = self.data.settings.theme
        if invert_secondary is None:
            invert_secondary = self.data.settings.invert_secondary
        if density_scale is None:
            density_scale = self.data.settings.scale
        if use_dark_theme is None:
            use_dark_theme = self.data.settings.use_dark_theme

        # Get and check the filename
        if use_dark_theme:
            stylesheet_file_name = STYLE_THEMES[theme_name.lower()][1]  # Dark mode
        else:
            stylesheet_file_name = STYLE_THEMES[theme_name.lower()][0]  # Light mode

        if stylesheet_file_name not in self.possible_stylesheet_file_names:
            logger.error(f'Stylesheet called "{stylesheet_file_name}" does not exist. Possible themes are: {self.possible_stylesheet_file_names}')
            return

        # Define some extra values
        extra = {
            # Button colors (use in designer with custom property called "class")
            # 'warning': '#dc3545',

            # Density Scale (for qt_material)
            'density_scale': density_scale,
        }

        # Set environment variables for text
        os.environ['PACKEDMC_BIGGER_TEXT_SIZE'] = str(18 + 4 * density_scale)
        os.environ['PACKEDMC_SELECTION_BUTTON_TEXT_SIZE'] = str(20 + 2 * density_scale)

        # Set environment variable for hover color, using opacity to get the format "rgba(...)", accepted by PyQT
        theme = get_theme(stylesheet_file_name, invert_secondary=invert_secondary)
        os.environ['PACKEDMC_FRAME_HOVER_COLOR'] = opacity(theme['secondaryLightColor'], 0.3)
        os.environ['PACKEDMC_FRAME_SELECTED_COLOR'] = opacity(theme['secondaryLightColor'], 0.7)
        os.environ['PACKEDMC_BUTTON_HOVER_COLOR'] = opacity(theme['primaryColor'], 0.1)
        os.environ['PACKEDMC_BUTTON_PRESSED_COLOR'] = opacity(theme['primaryColor'], 0.6)
        os.environ['PACKEDMC_PLAY_HOVER_COLOR'] = opacity(theme['primaryLightColor'], 0.9)

        # Apply the wanted stylesheet using custom special properties
        apply_stylesheet(self.application, theme=stylesheet_file_name, css_file=CUSTOM_STYLESHEET_FILE_PATH, extra=extra, invert_secondary=invert_secondary, style='windows11')

        # Set the variables and save them
        self.data.settings.theme = theme_name
        self.data.settings.use_dark_theme = use_dark_theme
        self.data.settings.invert_secondary = invert_secondary
        self.data.settings.scale = density_scale
        self.data.save()

    @staticmethod
    def make_name_unique(name: str, already_existing_elements: list[str]):
        # Define the instance name
        original_name = name
        i = 2
        # If an instance with this name already exists then append a number to the end of the instance name
        while name in already_existing_elements:
            name = original_name + ' ' + str(i)
            i += 1

        return name

    def close_packedmc_button_clicked(self, button_state: bool):
        self.data.settings.close_packedmc = button_state
        self.data.save()

    def show_mods_popup_button_clicked(self, button_state: bool):
        self.data.settings.show_mods_popup = button_state
        self.data.save()
