from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse

from app.api.dependencies import (
    get_current_user,
    get_deposit_service,
    get_wallet_service,
)
from app.core.exceptions import (
    InvalidAccessTokenError,
    OperationConflictError,
)
from app.schemas.auth import UserResponse
from app.schemas.deposit import DepositRequest, DepositResponse
from app.schemas.wallet import WalletResponse
from app.services.deposit import DepositService
from app.services.wallet import WalletService


router = APIRouter(prefix="/wallet", tags=["Wallet"])


@router.get("", response_model=WalletResponse)
def read_wallet(
    user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[WalletService, Depends(get_wallet_service)],
) -> WalletResponse:
    return service.get_balances(user.id)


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