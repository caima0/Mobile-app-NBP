class LoginAlreadyExistsError(Exception):
    """The normalized login is already registered."""


class InvalidAccessTokenError(Exception):
    """The access token is invalid or expired."""


class InvalidCredentialsError(Exception):
    """The login or password is incorrect."""


class OperationConflictError(Exception):
    """The operation ID was already used with different parameters."""
