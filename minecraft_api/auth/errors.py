class AuthError(Exception):
    """Login failed. The message is safe to show to the user."""


class AuthNetworkError(AuthError):
    """Authentication could not complete because a service was unreachable."""


class AccountNotOwnMinecraft(AuthError):
    pass
