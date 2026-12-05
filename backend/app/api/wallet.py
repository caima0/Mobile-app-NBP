from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user, get_wallet_service
from app.schemas.auth import UserResponse
from app.schemas.wallet import WalletResponse
from app.services.wallet import WalletService


router = APIRouter(prefix="/wallet", tags=["Wallet"])


@router.get("", response_model=WalletResponse)
def read_wallet(
    user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[WalletService, Depends(get_wallet_service)],
) -> WalletResponse:
    return service.get_balances(user.id)
