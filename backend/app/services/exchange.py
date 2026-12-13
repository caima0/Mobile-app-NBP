from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Context, Decimal, localcontext
from typing import Any
from uuid import UUID, uuid4

from app.core.exceptions import (
    ExchangeAmountLimitError,
    ExchangeAmountTooSmallError,
    ExternalDataUnavailableError,
    InvalidAccessTokenError,
    OperationConflictError,
    RateNotFoundError,
)
from app.db.unit_of_work import UnitOfWork
from app.models import Operation, Transaction, WalletBalance
from app.schemas.exchange import ExchangeRequest, ExchangeResponse
from app.services.exchange_calculator import ExchangeCalculator, MAX_EXCHANGE_AMOUNT
from app.services.fingerprints import exchange_fingerprint
from app.services.rates import RateService, WARSAW


MAX_RATE_AGE_DAYS = 7


@dataclass(frozen=True)
class ExchangeResult:
    http_status: int
    body: dict[str, Any]


class ExchangeService:
    def __init__(
        self,
        unit_of_work: UnitOfWork,
        rates: RateService,
        calculator: ExchangeCalculator,
    ) -> None:
        self._uow = unit_of_work
        self._rates = rates
        self._calculator = calculator

    def exchange(self, user_id: UUID, request: ExchangeRequest) -> ExchangeResult:
        fingerprint = exchange_fingerprint(request)
        try:
            saved = self._get_saved(user_id, request, fingerprint)
            self._uow.rollback()
            if saved is not None:
                return saved

            # Release the read transaction before waiting on the external API.
            try:
                table = self._rates.get_current()
            except (ExternalDataUnavailableError, RateNotFoundError):
                # Another request might have committed while NBP was unavailable.
                self._lock_user(user_id)
                saved = self._get_saved(user_id, request, fingerprint)
                self._uow.rollback()
                if saved is not None:
                    return saved
                raise

            self._lock_user(user_id)
            saved = self._get_saved(user_id, request, fingerprint)
            if saved is not None:
                self._uow.rollback()
                return saved

            age = (datetime.now(WARSAW).date() - table.effective_date).days
            if not 0 <= age <= MAX_RATE_AGE_DAYS:
                raise ExternalDataUnavailableError()

            foreign_currency = (
                request.target_currency
                if request.source_currency == "PLN" else request.source_currency
            )
            rate = next((r for r in table.rates if r.currency == foreign_currency), None)
            if rate is None:
                return self._reject(
                    user_id, request, fingerprint, 422,
                    "UNSUPPORTED_CURRENCY", "Currency is not available in NBP table C.",
                )

            try:
                calculation = self._calculator.calculate(request, rate)
            except ExchangeAmountTooSmallError:
                return self._reject(
                    user_id, request, fingerprint, 409,
                    "EXCHANGE_AMOUNT_TOO_SMALL", "Converted amount rounds to zero.",
                )
            except ExchangeAmountLimitError:
                return self._reject(
                    user_id, request, fingerprint, 409,
                    "EXCHANGE_AMOUNT_LIMIT_EXCEEDED", "Converted amount exceeds the limit.",
                )

            source = self._uow.wallets.get_balance(user_id, request.source_currency)
            if source is None or source.amount < request.source_amount:
                return self._reject(
                    user_id, request, fingerprint, 409,
                    "INSUFFICIENT_FUNDS", "Insufficient funds in the source currency.",
                )

            target = self._uow.wallets.get_balance(user_id, request.target_currency)
            with localcontext(Context(prec=60)):
                target_amount = (
                    target.amount if target is not None else Decimal("0.00")
                ) + calculation.target_amount
                source_amount = source.amount - request.source_amount
            if target_amount > MAX_EXCHANGE_AMOUNT:
                return self._reject(
                    user_id, request, fingerprint, 409,
                    "BALANCE_LIMIT_EXCEEDED", "The resulting balance exceeds the limit.",
                )

            now = datetime.now(timezone.utc)
            transaction_id = uuid4()
            response = ExchangeResponse(
                operation_id=request.operation_id,
                transaction_id=transaction_id,
                type=calculation.type,
                source_currency=request.source_currency,
                target_currency=request.target_currency,
                source_amount=request.source_amount,
                target_amount=calculation.target_amount,
                applied_rate=calculation.applied_rate,
                rate_date=table.effective_date,
                completed_at=now,
            )
            result = ExchangeResult(201, response.model_dump(mode="json"))
            self._record(user_id, request, fingerprint, result, now)
            self._uow.flush()

            source.amount = source_amount
            if target is None:
                self._uow.wallets.add(WalletBalance(
                    user_id=user_id, currency=request.target_currency, amount=target_amount,
                ))
            else:
                target.amount = target_amount
            self._uow.transactions.add(Transaction(
                id=transaction_id, user_id=user_id, operation_id=request.operation_id,
                source_currency=request.source_currency,
                target_currency=request.target_currency,
                source_amount=request.source_amount,
                target_amount=calculation.target_amount,
                applied_rate=calculation.applied_rate,
                rate_date=table.effective_date,
                executed_at=now,
            ))
            self._uow.commit()
            return result
        except Exception:
            self._uow.rollback()
            raise

    def _lock_user(self, user_id: UUID) -> None:
        if self._uow.users.lock_by_id(user_id) is None:
            raise InvalidAccessTokenError()

    def _get_saved(
        self, user_id: UUID, request: ExchangeRequest, fingerprint: str,
    ) -> ExchangeResult | None:
        operation = self._uow.operations.get(user_id, request.operation_id)
        if operation is None:
            return None
        operation_type = "BUY" if request.source_currency == "PLN" else "SELL"
        if operation.type != operation_type or operation.request_fingerprint != fingerprint:
            raise OperationConflictError()
        return ExchangeResult(operation.http_status, operation.response_body)

    def _reject(
        self, user_id: UUID, request: ExchangeRequest, fingerprint: str,
        http_status: int, code: str, message: str,
    ) -> ExchangeResult:
        result = ExchangeResult(http_status, {"detail": {"code": code, "message": message}})
        self._record(user_id, request, fingerprint, result, datetime.now(timezone.utc), code)
        self._uow.commit()
        return result

    def _record(
        self, user_id: UUID, request: ExchangeRequest, fingerprint: str,
        result: ExchangeResult, now: datetime, error_code: str | None = None,
    ) -> None:
        self._uow.operations.add(Operation(
            user_id=user_id, operation_id=request.operation_id,
            request_fingerprint=fingerprint,
            type="BUY" if request.source_currency == "PLN" else "SELL",
            status="SUCCEEDED" if error_code is None else "REJECTED",
            http_status=result.http_status, response_body=result.body,
            error_code=error_code, created_at=now, completed_at=now,
        ))
