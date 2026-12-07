from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.core.exceptions import (
    InvalidAccessTokenError,
    OperationConflictError,
)
from app.db.unit_of_work import UnitOfWork
from app.models import Operation, Transaction, WalletBalance
from app.schemas.deposit import DepositRequest, DepositResponse
from app.services.fingerprints import deposit_fingerprint


MAX_BALANCE = Decimal("999999999999999999.99")


@dataclass(frozen=True)
class DepositResult:
    http_status: int
    body: dict[str, Any]


class DepositService:
    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self._uow = unit_of_work

    def deposit(
        self,
        user_id: UUID,
        request: DepositRequest,
    ) -> DepositResult:
        try:
            user = self._uow.users.lock_by_id(user_id)
            if user is None:
                raise InvalidAccessTokenError()

            fingerprint = deposit_fingerprint(request)
            existing = self._uow.operations.get(
                user_id, request.operation_id
            )

            if existing is not None:
                if (
                    existing.type != "DEPOSIT"
                    or existing.request_fingerprint != fingerprint
                ):
                    raise OperationConflictError()

                result = DepositResult(
                    http_status=existing.http_status,
                    body=existing.response_body,
                )
                self._uow.rollback()
                return result

            balance = self._uow.wallets.get_balance(user_id, "PLN")
            current_amount = (
                balance.amount if balance is not None else Decimal("0.00")
            )
            new_amount = current_amount + request.amount
            now = datetime.now(timezone.utc)

            if new_amount > MAX_BALANCE:
                result = DepositResult(
                    http_status=409,
                    body={
                        "detail": {
                            "code": "BALANCE_LIMIT_EXCEEDED",
                            "message": "The resulting balance exceeds the limit.",
                        }
                    },
                )
                self._uow.operations.add(
                    Operation(
                        user_id=user_id,
                        operation_id=request.operation_id,
                        request_fingerprint=fingerprint,
                        type="DEPOSIT",
                        status="REJECTED",
                        http_status=result.http_status,
                        response_body=result.body,
                        error_code="BALANCE_LIMIT_EXCEEDED",
                        created_at=now,
                        completed_at=now,
                    )
                )
                self._uow.commit()
                return result

            transaction_id = uuid4()
            response = DepositResponse(
                operation_id=request.operation_id,
                transaction_id=transaction_id,
                amount=request.amount,
                completed_at=now,
            )
            result = DepositResult(
                http_status=201,
                body=response.model_dump(mode="json"),
            )

            self._uow.operations.add(
                Operation(
                    user_id=user_id,
                    operation_id=request.operation_id,
                    request_fingerprint=fingerprint,
                    type="DEPOSIT",
                    status="SUCCEEDED",
                    http_status=result.http_status,
                    response_body=result.body,
                    created_at=now,
                    completed_at=now,
                )
            )
            self._uow.flush()

            if balance is None:
                self._uow.wallets.add(
                    WalletBalance(
                        user_id=user_id,
                        currency="PLN",
                        amount=new_amount,
                    )
                )
            else:
                balance.amount = new_amount

            self._uow.transactions.add(
                Transaction(
                    id=transaction_id,
                    user_id=user_id,
                    operation_id=request.operation_id,
                    target_currency="PLN",
                    target_amount=request.amount,
                    executed_at=now,
                )
            )
            self._uow.commit()
            return result

        except Exception:
            self._uow.rollback()
            raise
