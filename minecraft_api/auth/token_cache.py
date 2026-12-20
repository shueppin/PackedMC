import logging

import msal
from msal_extensions import build_encrypted_persistence, PersistedTokenCache

from .config import MICROSOFT_CACHE_FILE

logger = logging.getLogger(__name__)


def build_token_cache() -> msal.SerializableTokenCache:
    """
    Encrypted cache on disk. Falls back to memory only (login needed on every start)
    when no OS encryption is available, never to plain text.
    """
    try:
        return PersistedTokenCache(build_encrypted_persistence(str(MICROSOFT_CACHE_FILE)))
    except Exception as e:
        logger.warning(f"No encrypted token storage available, tokens are kept in memory only: {e}")
        return msal.SerializableTokenCache()
