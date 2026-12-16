class LoginAlreadyExistsError(Exception):
    """The normalized login is already registered."""


class InvalidAccessTokenError(Exception):
    """The access token is invalid or expired."""


class InvalidCredentialsError(Exception):
    """The login or password is incorrect."""


class OperationConflictError(Exception):
    """The operation ID was already used with different parameters."""


class OperationResultNotFoundError(Exception):
    """No committed result is visible for this owner and operation ID."""


class RateNotFoundError(Exception):
    """No rates were published for the requested date."""


class ExternalDataUnavailableError(Exception):
    """The external source is unavailable or returned invalid data."""


class InvalidRateDateError(Exception):
    """The requested publication date is outside the supported range."""


class ExchangeAmountTooSmallError(Exception):
    """The converted amount rounds to zero."""


class ExchangeAmountLimitError(Exception):
    """The converted amount exceeds the supported monetary range."""
