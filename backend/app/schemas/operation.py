from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OperationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    operation_id: UUID
    type: Literal["DEPOSIT", "BUY", "SELL"]
    status: Literal["SUCCEEDED", "REJECTED"]
    http_status: int = Field(ge=200, le=499)
    response_body: dict[str, Any]
    created_at: datetime
    completed_at: datetime
    error_code: str | None
