from PyQt6.QtWidgets import QStackedWidget, QPushButton, QWidget, QSpinBox, QLineEdit, QComboBox, QFrame, QCheckBox, QTextBrowser, QLabel

''' 
Type hints for interface.ui
'''


class MainWindowElements:
    # Main Page
    PAGE_CONTAINER: QStackedWidget
    INSTANCES_PAGE_BUTTON: QPushButton
    MODS_PAGE_BUTTON: QPushButton
    SETTINGS_PAGE_BUTTON: QPushButton

    # Instances Page Placeholder (replaced by dynamic widget)
    INSTANCES_PAGE_PLACEHOLDER: QWidget

    # Instance edit page
    INSTANCES_BACK_BUTTON: QPushButton
    BROWSE_MINECRAFT_PATH_BUTTON: QPushButton
    INSTANCE_MODS_DISPLAY_CONTAINER: QFrame
    INSTANCE_NAME: QLineEdit
    DELETE_INSTANCE_BUTTON: QPushButton
    INSTANCE_TYPE_SELECTION: QComboBox
    MINECRAFT_DIRECTORY_PATH: QLineEdit
    INSTANCE_VERSION_SELECTION: QComboBox
    ADVANCED_SETTINGS_BUTTON: QPushButton
    USE_STANDARD_OPTIONS: QCheckBox
    RESET_MINECRAFT_PATH_BUTTON: QPushButton
    INSTANCE_FAVOURITE_BUTTON: QPushButton

    # Mods Page Placeholder (replaced by dynamic widget)
    MODS_PAGE_PLACEHOLDER: QWidget

    # Mod edit page
    MOD_NAME: QLineEdit
    MODS_BACK_BUTTON: QPushButton
    MOD_URL: QLineEdit
    MOD_DESCRIPTION: QTextBrowser
    DELETE_MOD_BUTTON: QPushButton
    MOD_VERSIONS: QTextBrowser
    MOD_LOADER: QTextBrowser
    MOD_TAG_SELECTION_LIST: QWidget
    MOD_EDIT_TAGS_BUTTON: QPushButton

    # Settings Page
    STYLES_SELECTION_LIST: QWidget
    SCALE_SELECTION: QSpinBox
    SWITCH_SECONDARY_COLOR: QCheckBox
    CLOSE_PACKEDMC_BUTTON: QCheckBox
    USE_DARK_THEME: QCheckBox
    CREATE_BACKUP_BUTTON: QPushButton
    RESTORE_BACKUP_BUTTON: QPushButton
    DELETE_BACKUP_BUTTON: QPushButton
    DATA_BACKUP_LIST: QWidget
    SHOW_CONSOLE_BUTTON: QCheckBox
    PACKEDMC_VERSION: QLabel
    OPEN_PACKEDMC_DIRECTORY: QPushButton
    SHOW_MODS_POPUP: QCheckBox
    MINECRAFT_LAUNCH_TYPE_SELECTION: QComboBox
