from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.exceptions import InvalidAccessTokenError
from app.db.unit_of_work import SqlAlchemyUnitOfWork, UnitOfWork
from app.integrations.nbp import RateProvider
from app.schemas.auth import UserResponse
from app.security.passwords import PasswordHasher
from app.security.tokens import TokenProvider
from app.services.auth import AuthService
from app.services.deposit import DepositService
from app.services.exchange import ExchangeService
from app.services.exchange_calculator import ExchangeCalculator
from app.services.history import HistoryService
from app.services.operations import OperationService
from app.services.rates import RateService
from app.services.wallet import WalletService


bearer_scheme = HTTPBearer(auto_error=False, bearerFormat="JWT")


def get_rate_provider(request: Request) -> RateProvider:
    return request.app.state.rate_provider


def get_rate_service(
    provider: Annotated[RateProvider, Depends(get_rate_provider)],
) -> RateService:
    return RateService(provider)


def get_unit_of_work(request: Request) -> Iterator[UnitOfWork]:
    with request.app.state.database.session() as session:
        yield SqlAlchemyUnitOfWork(session)


def get_password_hasher(request: Request) -> PasswordHasher:
    return request.app.state.password_hasher


def get_token_provider(request: Request) -> TokenProvider:
    return request.app.state.token_provider


def get_auth_service(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    password_hasher: Annotated[
        PasswordHasher, Depends(get_password_hasher)
    ],
) -> AuthService:
    return AuthService(unit_of_work, password_hasher)


def get_wallet_service(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> WalletService:
    return WalletService(unit_of_work)


def get_history_service(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> HistoryService:
    return HistoryService(unit_of_work)


def get_operation_service(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> OperationService:
    return OperationService(unit_of_work)


def get_deposit_service(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> DepositService:
    return DepositService(unit_of_work)


def get_exchange_service(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    rates: Annotated[RateService, Depends(get_rate_service)],
) -> ExchangeService:
    return ExchangeService(unit_of_work, rates, ExchangeCalculator())


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    token_provider: Annotated[TokenProvider, Depends(get_token_provider)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={
            "code": "INVALID_ACCESS_TOKEN",
            "message": "A valid access token is required.",
        },
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise unauthorized

    try:
        user_id = token_provider.verify(credentials.credentials)
        return service.get_current_user(user_id)
    except InvalidAccessTokenError:
        raise unauthorized from None
