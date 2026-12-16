from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse

from app.api.dependencies import (
    get_current_user,
    get_deposit_service,
    get_exchange_service,
    get_history_service,
    get_wallet_service,
)
from app.core.exceptions import (
    InvalidAccessTokenError,
    OperationConflictError,
)
from app.schemas.auth import UserResponse
from app.schemas.deposit import DepositRequest, DepositResponse
from app.schemas.exchange import ExchangeRequest, ExchangeResponse
from app.schemas.history import HistoryPagination, HistoryResponse
from app.schemas.wallet import WalletResponse
from app.services.deposit import DepositService
from app.services.exchange import ExchangeService
from app.services.history import HistoryService
from app.services.wallet import WalletService


router = APIRouter(prefix="/wallet", tags=["Wallet"])


@router.get("", response_model=WalletResponse)
def read_wallet(
    user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[WalletService, Depends(get_wallet_service)],
) -> WalletResponse:
    return service.get_balances(user.id)


@router.get(
    "/history",
    response_model=HistoryResponse,
    responses={401: {"description": "Authentication required"}},
)
def read_history(
    pagination: Annotated[HistoryPagination, Query()],
    user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[HistoryService, Depends(get_history_service)],
) -> HistoryResponse:
    return service.get_history(user.id, pagination)


@router.post(
    "/deposits",
    response_model=DepositResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"description": "Authentication required"},
        409: {"description": "Operation conflict or balance limit exceeded"},
    },
)
def deposit(
    request: DepositRequest,
    user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[DepositService, Depends(get_deposit_service)],
) -> JSONResponse:
    try:
        result = service.deposit(user.id, request)
    except OperationConflictError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "OPERATION_CONFLICT",
                "message": "Operation ID was used with different parameters.",
            },
        ) from None
    except InvalidAccessTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "INVALID_ACCESS_TOKEN",
                "message": "A valid access token is required.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    return JSONResponse(
        status_code=result.http_status,
        content=result.body,
    )


@router.post(
    "/exchanges",
    response_model=ExchangeResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "No NBP rates available"},
        409: {"description": "Operation conflict, insufficient funds or amount limit"},
        422: {"description": "Invalid request or unsupported currency"},
        503: {"description": "NBP rates unavailable, invalid or too old"},
    },
)
def exchange(
    request: ExchangeRequest,
    user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[ExchangeService, Depends(get_exchange_service)],
) -> JSONResponse:
    try:
        result = service.exchange(user.id, request)
    except OperationConflictError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "OPERATION_CONFLICT",
                "message": "Operation ID was used with different parameters.",
            },
        ) from None
    except InvalidAccessTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "INVALID_ACCESS_TOKEN",
                "message": "A valid access token is required.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    return JSONResponse(status_code=result.http_status, content=result.body)
