import logging

from .account_cache import cache_minecraft_account, get_cached_minecraft_account
from .errors import AuthNetworkError
from .microsoft import get_microsoft_token
from .minecraft_services import get_minecraft_account

logger = logging.getLogger(__name__)


def get_account() -> dict:
    """
    Returns a fresh authenticated account, or a cached offline-only profile when services are unreachable.
    Blocks while the user logs in, so call it from a worker thread.
    """
    try:
        account = get_minecraft_account(get_microsoft_token())
        cache_minecraft_account(account)
        return account
    except AuthNetworkError:
        account = get_cached_minecraft_account()
        if account is None:
            raise
        logger.warning("Authentication services are unreachable; launching with the cached Minecraft account.")
        return account
