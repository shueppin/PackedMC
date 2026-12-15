import logging

import msal

from .config import CLIENT_ID, AUTHORITY, SCOPES
from .errors import AuthError
from .token_cache import build_token_cache

logger = logging.getLogger(__name__)

_app = msal.PublicClientApplication(CLIENT_ID, authority=AUTHORITY, token_cache=build_token_cache())


def get_microsoft_token(timeout: int = 300) -> str:
    """
    Returns a Microsoft access token. Uses the cache/refresh token silently and only opens
    the system browser (with a local redirect server handled by MSAL) when that is not possible.
    """
    accounts = _app.get_accounts()
    if accounts:
        result = _app.acquire_token_silent(SCOPES, account=accounts[0])
        if result and "access_token" in result:
            return result["access_token"]
        logger.info("Silent login failed, asking the user to log in again.")

    result = _app.acquire_token_interactive(SCOPES, prompt="select_account", timeout=timeout)
    if "access_token" not in result:
        raise AuthError(result.get("error_description") or result.get("error") or "Microsoft login failed.")
    return result["access_token"]


def logout():
    for account in _app.get_accounts():
        _app.remove_account(account)
