from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.rates import RateValue


MoneyAmount = Annotated[
    Decimal,
    Field(
        gt=0,
        max_digits=20,
        decimal_places=2,
        allow_inf_nan=False,
    ),
]

CurrencyCode = Annotated[
    str,
    Field(pattern=r"^[A-Z]{3}$"),
]


class ExchangeRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        hide_input_in_errors=True,
    )

    operation_id: UUID
    source_currency: CurrencyCode
    target_currency: CurrencyCode
    source_amount: MoneyAmount

    @field_validator(
        "source_currency",
        "target_currency",
        mode="before",
    )
    @classmethod
    def normalize_currency(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("source_amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        return value.quantize(Decimal("0.01"))

    @model_validator(mode="after")
    def validate_currency_pair(self) -> Self:
        if self.source_currency == self.target_currency:
            raise ValueError("Source and target currencies must differ.")

        if "PLN" not in (
            self.source_currency,
            self.target_currency,
        ):
            raise ValueError("One currency must be PLN.")

        return self


class ExchangeResponse(BaseModel):
    operation_id: UUID
    transaction_id: UUID
    status: Literal["SUCCEEDED"] = "SUCCEEDED"
    type: Literal["BUY", "SELL"]
    source_currency: CurrencyCode
    target_currency: CurrencyCode
    source_amount: MoneyAmount
    target_amount: MoneyAmount
    applied_rate: RateValue
    rate_date: date
    completed_at: datetime
