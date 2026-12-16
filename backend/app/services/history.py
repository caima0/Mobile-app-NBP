from uuid import UUID

from app.db.unit_of_work import UnitOfWork
from app.schemas.history import HistoryPagination, HistoryResponse, TransactionHistoryItem


class HistoryService:
    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self._uow = unit_of_work

    def get_history(self, user_id: UUID, pagination: HistoryPagination) -> HistoryResponse:
        rows = self._uow.transactions.get_history(
            user_id, limit=pagination.limit + 1, offset=pagination.offset,
        )
        has_more = len(rows) > pagination.limit
        items = [
            TransactionHistoryItem(
                transaction_id=transaction.id,
                operation_id=transaction.operation_id,
                type=operation_type,
                source_currency=transaction.source_currency,
                target_currency=transaction.target_currency,
                source_amount=transaction.source_amount,
                target_amount=transaction.target_amount,
                applied_rate=transaction.applied_rate,
                rate_date=transaction.rate_date,
                executed_at=transaction.executed_at,
            )
            for transaction, operation_type in rows[:pagination.limit]
        ]
        return HistoryResponse(
            items=items,
            limit=pagination.limit,
            offset=pagination.offset,
            has_more=has_more,
            next_offset=pagination.offset + pagination.limit if has_more else None,
        )
