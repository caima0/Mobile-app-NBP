from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "operation_id"],
            ["operations.user_id", "operations.operation_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("user_id", "operation_id"),
        CheckConstraint(
            "target_amount > 0 AND target_amount <> 'NaN'::numeric",
            name="target_amount_positive",
        ),
        CheckConstraint(
            "target_currency ~ '^[A-Z]{3}$'",
            name="target_currency_format",
        ),
        CheckConstraint(
            """
            (
                source_currency IS NULL
                AND source_amount IS NULL
                AND applied_rate IS NULL
                AND rate_date IS NULL
                AND target_currency = 'PLN'
            )
            OR
            (
                source_currency IS NOT NULL
                AND source_amount IS NOT NULL
                AND applied_rate IS NOT NULL
                AND rate_date IS NOT NULL
                AND source_currency ~ '^[A-Z]{3}$'
                AND source_currency <> target_currency
                AND (
                    (source_currency = 'PLN' AND target_currency <> 'PLN')
                    OR
                    (source_currency <> 'PLN' AND target_currency = 'PLN')
                )
                AND source_amount > 0
                AND source_amount <> 'NaN'::numeric
                AND applied_rate > 0
                AND applied_rate <> 'NaN'::numeric
            )
            """,
            name="movement_fields_consistent",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    operation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)

    target_currency: Mapped[str] = mapped_column(
        String(3), nullable=False
    )
    target_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 2), nullable=False
    )
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    source_currency: Mapped[str | None] = mapped_column(String(3))
    source_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    applied_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 10))
    rate_date: Mapped[date | None] = mapped_column(Date)