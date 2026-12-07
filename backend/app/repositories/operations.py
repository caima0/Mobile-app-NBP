from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import Operation


class OperationRepository(Protocol):
    def get(
        self,
        user_id: UUID,
        operation_id: UUID,
    ) -> Operation | None:
        ...

    def add(self, operation: Operation) -> None:
        ...


class SqlAlchemyOperationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(
        self,
        user_id: UUID,
        operation_id: UUID,
    ) -> Operation | None:
        return self._session.get(Operation, (user_id, operation_id))

    def add(self, operation: Operation) -> None:
        self._session.add(operation)