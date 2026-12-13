from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


RateValue = Annotated[
    Decimal,
    Field(
        gt=0,
        max_digits=20,
        decimal_places=10,
        allow_inf_nan=False,
    ),
]


class CurrencyRate(BaseModel):
    model_config = ConfigDict(frozen=True)

    currency: str = Field(pattern=r"^[A-Z]{3}$")
    bid: RateValue
    ask: RateValue

    @model_validator(mode="after")
    def validate_spread(self) -> Self:
        if self.bid > self.ask:
            raise ValueError("Bid must not exceed ask")
        return self


class RatesResponse(BaseModel):
    source: Literal["NBP"] = "NBP"
    table: Literal["C"] = "C"
    table_number: str = Field(min_length=1)
    effective_date: date
    rates: list[CurrencyRate] = Field(min_length=1)
