import logging

import msal
import requests

from .config import CLIENT_ID, AUTHORITY, SCOPES
from .errors import AuthError, AuthNetworkError
from .token_cache import build_token_cache

logger = logging.getLogger(__name__)

_app = msal.PublicClientApplication(CLIENT_ID, authority=AUTHORITY, token_cache=build_token_cache())


def _is_network_error(*messages: str | None) -> bool:
    details = " ".join(message or "" for message in messages).lower()
    return any(indicator in details for indicator in (
        "temporarily_unavailable",
        "server_error",
        "connection",
        "network",
        "timeout",
        "timed out",
        "unreachable",
        "getaddrinfo",
        "failed to establish",
    ))


def get_microsoft_token(timeout: int = 300) -> str:
    """
    Returns a Microsoft access token. Uses the cache/refresh token silently and only opens
    the system browser (with a local redirect server handled by MSAL) when that is not possible.
    """
    accounts = _app.get_accounts()
    if accounts:
        try:
            result = _app.acquire_token_silent(SCOPES, account=accounts[0])
        except requests.RequestException as e:
            raise AuthNetworkError(f"Could not reach Microsoft authentication: {e}") from e
        if result and "access_token" in result:
            return result["access_token"]
        if result and _is_network_error(result.get("error"), result.get("error_description")):
            raise AuthNetworkError(result.get("error_description") or result.get("error"))
        logger.info("Silent login failed, asking the user to log in again.")

    try:
        result = _app.acquire_token_interactive(SCOPES, prompt="select_account", timeout=timeout)
    except requests.RequestException as e:
        raise AuthNetworkError(f"Could not reach Microsoft authentication: {e}") from e
    if "access_token" not in result:
        if _is_network_error(result.get("error"), result.get("error_description")):
            raise AuthNetworkError(result.get("error_description") or result.get("error"))
        raise AuthError(result.get("error_description") or result.get("error") or "Microsoft login failed.")
    return result["access_token"]


def logout():
    for account in _app.get_accounts():
        _app.remove_account(account)
