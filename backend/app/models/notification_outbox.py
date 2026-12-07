from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"

    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            name="uq_notification_outbox_idempotency_key",
        ),
        CheckConstraint(
            "status IN ("
            "'PENDING', 'PROCESSING', 'RETRY', "
            "'SENT', 'DELIVERED', 'FAILED'"
            ")",
            name="ck_notification_outbox_status",
        ),
        CheckConstraint(
            "channel IN ('sms', 'voice_call', 'push_notification')",
            name="ck_notification_outbox_channel",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_notification_outbox_attempt_count",
        ),
        CheckConstraint(
            "max_attempts >= 1",
            name="ck_notification_outbox_max_attempts",
        ),
        Index(
            "ix_notification_outbox_status",
            "status",
        ),
        Index(
            "ix_notification_outbox_next_attempt",
            "next_attempt_at",
        ),
        Index(
            "ix_notification_outbox_lease",
            "lease_expires_at",
        ),
        Index(
            "ix_notification_outbox_event",
            "emergency_event_id",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    emergency_event_id: Mapped[int] = mapped_column(
        ForeignKey(
            "emergency_events.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    recipient_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    recipient_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    recipient_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    recipient_phone: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    relationship: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    channel: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    priority: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
        server_default="5",
    )

    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    lease_token: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    provider: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    provider_message_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        Text,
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
