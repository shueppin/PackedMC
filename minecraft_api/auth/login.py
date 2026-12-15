from .microsoft import get_microsoft_token
from .minecraft_services import get_minecraft_account


def get_account() -> dict:
    """
    Returns a fresh account with id, name and access_token.
    Blocks while the user logs in, so call it from a worker thread.
    """
    return get_minecraft_account(get_microsoft_token())
