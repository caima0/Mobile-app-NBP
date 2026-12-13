from dataclasses import dataclass
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext
from typing import Literal

from app.core.exceptions import (
    ExchangeAmountLimitError,
    ExchangeAmountTooSmallError,
)
from app.schemas.exchange import ExchangeRequest
from app.schemas.rates import CurrencyRate


MAX_EXCHANGE_AMOUNT = Decimal("999999999999999999.99")
CENT = Decimal("0.01")


@dataclass(frozen=True)
class ExchangeCalculation:
    type: Literal["BUY", "SELL"]
    applied_rate: Decimal
    target_amount: Decimal


class ExchangeCalculator:
    def calculate(
        self,
        request: ExchangeRequest,
        rate: CurrencyRate,
    ) -> ExchangeCalculation:
        buying = request.source_currency == "PLN"
        foreign_currency = (
            request.target_currency if buying else request.source_currency
        )
        if rate.currency != foreign_currency:
            raise ValueError("Rate currency does not match the exchange pair.")

        applied_rate = rate.ask if buying else rate.bid
        # Precision exceeds the maximum sizes of the validated money/rate fields.
        # A separate context makes the result independent of caller precision.
        with localcontext(Context(prec=60, rounding=ROUND_HALF_UP)):
            raw_amount = (
                request.source_amount / applied_rate
                if buying else request.source_amount * applied_rate
            )
            target_amount = raw_amount.quantize(CENT, rounding=ROUND_HALF_UP)

        if target_amount == 0:
            raise ExchangeAmountTooSmallError()
        if target_amount > MAX_EXCHANGE_AMOUNT:
            raise ExchangeAmountLimitError()

        return ExchangeCalculation(
            type="BUY" if buying else "SELL",
            applied_rate=applied_rate,
            target_amount=target_amount,
        )
