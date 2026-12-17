from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class PushDeliveryLedger(Base):
    __tablename__ = "push_delivery_ledger"

    __table_args__ = (
        UniqueConstraint(
            "outbox_job_id",
            "user_device_id",
            name="uq_push_delivery_job_device",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'ACCEPTED', 'FAILED')",
            name="ck_push_delivery_ledger_status",
        ),
        Index(
            "ix_push_delivery_ledger_job_status",
            "outbox_job_id",
            "status",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    outbox_job_id: Mapped[int] = mapped_column(
        ForeignKey(
            "notification_outbox.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    user_device_id: Mapped[int] = mapped_column(
        ForeignKey(
            "user_devices.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
    )

    provider_message_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
