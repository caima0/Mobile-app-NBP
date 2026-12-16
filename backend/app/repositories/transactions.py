from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Operation, Transaction


class TransactionRepository(Protocol):
    def add(self, transaction: Transaction) -> None:
        ...

    def get_history(
        self, user_id: UUID, limit: int, offset: int,
    ) -> list[tuple[Transaction, str]]:
        ...


class SqlAlchemyTransactionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, transaction: Transaction) -> None:
        self._session.add(transaction)

    def get_history(
        self, user_id: UUID, limit: int, offset: int,
    ) -> list[tuple[Transaction, str]]:
        statement = (
            select(Transaction, Operation.type)
            .join(Operation, (
                (Transaction.user_id == Operation.user_id)
                & (Transaction.operation_id == Operation.operation_id)
            ))
            .where(Transaction.user_id == user_id, Operation.status == "SUCCEEDED")
            .order_by(Transaction.executed_at.desc(), Transaction.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return [(transaction, operation_type) for transaction, operation_type in self._session.execute(statement)]
