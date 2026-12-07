from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import WalletBalance


class WalletRepository(Protocol):
    def get_balances(self, user_id: UUID) -> list[WalletBalance]:
        ...

    def get_balance(
        self,
        user_id: UUID,
        currency: str,
    ) -> WalletBalance | None:
        ...

    def add(self, balance: WalletBalance) -> None:
        ...


class SqlAlchemyWalletRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_balances(self, user_id: UUID) -> list[WalletBalance]:
        statement = (
            select(WalletBalance)
            .where(WalletBalance.user_id == user_id)
            .order_by(WalletBalance.currency)
        )
        return list(self._session.scalars(statement))

    def get_balance(
        self,
        user_id: UUID,
        currency: str,
    ) -> WalletBalance | None:
        statement = (
            select(WalletBalance)
            .where(
                WalletBalance.user_id == user_id,
                WalletBalance.currency == currency,
            )
            .execution_options(populate_existing=True)
        )
        return self._session.scalar(statement)

    def add(self, balance: WalletBalance) -> None:
        self._session.add(balance)
