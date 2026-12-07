from typing import Protocol

from sqlalchemy.orm import Session

from app.models import Transaction


class TransactionRepository(Protocol):
    def add(self, transaction: Transaction) -> None:
        ...


class SqlAlchemyTransactionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, transaction: Transaction) -> None:
        self._session.add(transaction)