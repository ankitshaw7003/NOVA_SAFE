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


class EmergencyDispatchClaim(Base):
    __tablename__ = "emergency_dispatch_claims"

    __table_args__ = (
        UniqueConstraint(
            "emergency_event_id",
            "recipient_key",
            "channel",
            name="uq_emergency_dispatch_claim_identity",
        ),
        CheckConstraint(
            "status IN ('IN_PROGRESS', 'COMPLETED', 'FAILED')",
            name="ck_emergency_dispatch_claim_status",
        ),
        CheckConstraint(
            "attempt_number >= 1",
            name="ck_emergency_dispatch_claim_attempt",
        ),
        Index(
            "ix_emergency_dispatch_claims_status",
            "status",
        ),
        Index(
            "ix_emergency_dispatch_claims_lease",
            "lease_expires_at",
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

    recipient_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    channel: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="IN_PROGRESS",
    )

    attempt_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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
