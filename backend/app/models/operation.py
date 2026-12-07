from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (
        CheckConstraint(
            "type IN ('DEPOSIT', 'BUY', 'SELL')",
            name="type_allowed",
        ),
        CheckConstraint(
            "status IN ('SUCCEEDED', 'REJECTED')",
            name="status_allowed",
        ),
        CheckConstraint(
            "request_fingerprint ~ '^[0-9a-f]{64}$'",
            name="fingerprint_format",
        ),
        CheckConstraint(
            """
            (
                status = 'SUCCEEDED'
                AND http_status BETWEEN 200 AND 299
                AND error_code IS NULL
            )
            OR
            (
                status = 'REJECTED'
                AND http_status BETWEEN 400 AND 499
                AND error_code IS NOT NULL
            )
            """,
            name="result_consistent",
        ),
        CheckConstraint(
            "jsonb_typeof(response_body) = 'object'",
            name="response_object",
        ),
        CheckConstraint(
            "completed_at >= created_at",
            name="timestamps_ordered",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    operation_id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
    )
    request_fingerprint: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    http_status: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    response_body: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    error_code: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )