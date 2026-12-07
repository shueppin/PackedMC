class AuthError(Exception):
    """Login failed. The message is safe to show to the user."""


class AccountNotOwnMinecraft(AuthError):
    pass
