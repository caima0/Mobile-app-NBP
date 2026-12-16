from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class HistoryPagination(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2_147_483_647)


class TransactionHistoryItem(BaseModel):
    transaction_id: UUID
    operation_id: UUID
    type: Literal["DEPOSIT", "BUY", "SELL"]
    status: Literal["SUCCEEDED"] = "SUCCEEDED"
    source_currency: str | None
    target_currency: str
    source_amount: Decimal | None
    target_amount: Decimal
    applied_rate: Decimal | None
    rate_date: date | None
    executed_at: datetime


class HistoryResponse(BaseModel):
    items: list[TransactionHistoryItem]
    limit: int
    offset: int
    has_more: bool
    next_offset: int | None
