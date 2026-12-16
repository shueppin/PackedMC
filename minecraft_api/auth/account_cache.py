import json
import logging

from msal_extensions import build_encrypted_persistence

from .config import ACCOUNT_CACHE_FILE

_CACHED_ACCOUNT: dict | None = None
logger = logging.getLogger(__name__)


def get_cached_minecraft_account() -> dict | None:
    """Load the last Minecraft profile from encrypted local storage for offline play."""
    global _CACHED_ACCOUNT
    if _CACHED_ACCOUNT is not None:
        return _CACHED_ACCOUNT.copy()

    try:
        persistence = build_encrypted_persistence(str(ACCOUNT_CACHE_FILE))
        account = json.loads(persistence.load() or "null")
    except FileNotFoundError:
        return None
    except Exception as e:
        logger.warning("Could not load the encrypted Minecraft account cache: %s", e)
        return None

    if not isinstance(account, dict) or not all(
        isinstance(account.get(key), str) and account[key]
        for key in ("id", "name")
    ):
        return None

    offline_account = {"id": account["id"], "name": account["name"], "offline": True}
    _CACHED_ACCOUNT = offline_account
    return offline_account.copy()


def cache_minecraft_account(account: dict) -> None:
    """Save only the profile ID and name using OS-backed encryption."""
    global _CACHED_ACCOUNT
    cached_account = {"id": account["id"], "name": account["name"]}
    _CACHED_ACCOUNT = None
    try:
        persistence = build_encrypted_persistence(str(ACCOUNT_CACHE_FILE))
        persistence.save(json.dumps(cached_account))
        _CACHED_ACCOUNT = {"id": cached_account["id"], "name": cached_account["name"], "offline": True}
    except Exception as e:
        logger.warning("Could not save the encrypted Minecraft account cache: %s", e)
        try:
            ACCOUNT_CACHE_FILE.unlink(missing_ok=True)
        except OSError as cleanup_error:
            logger.error("Could not delete the old Minecraft account cache: %s", cleanup_error)
