from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
    relationship as orm_relationship,
)

from app.db.database import Base


class EmergencyAlertDispatch(Base):
    __tablename__ = "emergency_alert_dispatches"

    __table_args__ = (
        Index(
            "ix_emergency_alert_dispatches_event_id",
            "emergency_event_id",
        ),
        Index(
            "ix_emergency_alert_dispatches_status",
            "status",
        ),
        Index(
            "ix_emergency_alert_dispatches_created_at",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    emergency_event_id: Mapped[int] = mapped_column(
        ForeignKey(
            "emergency_events.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    recipient_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    recipient_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    recipient_phone: Mapped[str | None] = mapped_column(
        String(20),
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

    provider: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    provider_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    attempt_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    emergency_event = orm_relationship(
        "EmergencyEventRecord",
        back_populates="dispatches",
    )
