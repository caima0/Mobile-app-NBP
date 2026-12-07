from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


DepositAmount = Annotated[
    Decimal,
    Field(
        gt=0,
        max_digits=20,
        decimal_places=2,
        allow_inf_nan=False,
    ),
]


class DepositRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        hide_input_in_errors=True,
    )

    operation_id: UUID
    amount: DepositAmount

    @field_validator("amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        return value.quantize(Decimal("0.01"))


class DepositResponse(BaseModel):
    operation_id: UUID
    transaction_id: UUID
    status: Literal["SUCCEEDED"] = "SUCCEEDED"
    currency: Literal["PLN"] = "PLN"
    amount: DepositAmount
    completed_at: datetime