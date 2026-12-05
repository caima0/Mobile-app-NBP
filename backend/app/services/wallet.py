from uuid import UUID

from app.db.unit_of_work import UnitOfWork
from app.schemas.wallet import BalanceResponse, WalletResponse


class WalletService:
    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self._uow = unit_of_work

    def get_balances(self, user_id: UUID) -> WalletResponse:
        balances = self._uow.wallets.get_balances(user_id)

        return WalletResponse(
            balances=[
                BalanceResponse.model_validate(balance)
                for balance in balances
            ]
        )
