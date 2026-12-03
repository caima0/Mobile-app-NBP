class LoginAlreadyExistsError(Exception):
    """The normalized login is already registered."""


class InvalidAccessTokenError(Exception):
    """The access token is invalid or expired."""
