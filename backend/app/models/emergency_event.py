from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


@dataclass
class EmergencyEvent:
    event_type: str
    confidence: float
    severity: float
    risk_score: float
    risk_level: str
    confirmed: bool
    emergency_action_required: bool
    created_at: datetime


def create_emergency_event(
    event_type: str,
    confidence: float,
    severity: float,
    risk_score: float,
    risk_level: str,
    confirmed: bool,
    emergency_action_required: bool,
) -> EmergencyEvent:
    return EmergencyEvent(
        event_type=event_type,
        confidence=round(confidence, 2),
        severity=round(severity, 2),
        risk_score=round(risk_score, 2),
        risk_level=risk_level,
        confirmed=confirmed,
        emergency_action_required=emergency_action_required,
        created_at=datetime.utcnow(),
    )


class EmergencyEventRecord(Base):
    __tablename__ = "emergency_events"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    emergency_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    severity: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    risk_level: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    risk_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    confirmed: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    emergency_action_required: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    latitude: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    longitude: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="ACTIVE",
    )

    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        server_default=func.now(),
    )

    user = relationship(
        "User",
        back_populates="emergency_events",
    )

    dispatches = relationship(
        "EmergencyAlertDispatch",
        back_populates="emergency_event",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
