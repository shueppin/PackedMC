from pathlib import Path
from utils.file_paths import PACKEDMC_MINECRAFT_DATA_DIRECTORY

CLIENT_ID = "3d2468d3-bac1-4110-97f6-67869b5d2ee0"
AUTHORITY = "https://login.microsoftonline.com/consumers"  # Personal Microsoft accounts only
SCOPES = ["XboxLive.signin"]  # MSAL adds offline_access (refresh tokens) by itself

MICROSOFT_CACHE_FILE = Path(PACKEDMC_MINECRAFT_DATA_DIRECTORY) / "msal_cache.bin"
ACCOUNT_CACHE_FILE = Path(PACKEDMC_MINECRAFT_DATA_DIRECTORY) / "minecraft_account.bin"
