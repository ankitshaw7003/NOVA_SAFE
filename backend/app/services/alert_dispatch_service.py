from dataclasses import dataclass
from typing import Callable

from sqlalchemy.orm import Session

from app.providers.legacy_mock_push_provider import LegacyMockPushNotificationProvider
from app.providers.sms_provider import SMSProvider
from app.providers.voice_provider import VoiceProvider
from app.services.alert_dispatch_persistence_service import (
    persist_alert_dispatch,
)
from app.services.dispatch_claim_service import (
    claim_dispatch,
    complete_dispatch_claim,
    create_recipient_key,
    fail_dispatch_claim,
)
from app.services.emergency_alert_service import EmergencyAlert


@dataclass
class AlertDispatchResult:
    recipient_name: str
    recipient_phone: str
    channel: str
    priority: str
    status: str
    provider: str
    message: str
    dispatch_id: int
    attempt_number: int


sms_provider = SMSProvider()
voice_provider = VoiceProvider()
push_provider = LegacyMockPushNotificationProvider()


def _persist_result(
    db: Session,
    emergency_event_id: int,
    alert: EmergencyAlert,
    channel: str,
    provider: str,
    dispatch_status: str,
    message: str,
) -> AlertDispatchResult:

    record = persist_alert_dispatch(
        db=db,
        emergency_event_id=emergency_event_id,
        recipient_type=alert.recipient_type,
        recipient_name=alert.recipient_name,
        recipient_phone=alert.recipient_phone,
        relationship=alert.relationship,
        channel=channel,
        priority=alert.priority,
        provider=provider,
        status=dispatch_status,
        provider_message=message,
    )

    return AlertDispatchResult(
        recipient_name=alert.recipient_name,
        recipient_phone=alert.recipient_phone,
        channel=channel,
        priority=alert.priority,
        status=record.status,
        provider=provider,
        message=message,
        dispatch_id=record.id,
        attempt_number=record.attempt_number,
    )


def dispatch_sms(
    alert: EmergencyAlert,
    db: Session,
    emergency_event_id: int,
) -> AlertDispatchResult:

    try:
        result = sms_provider.send(
            phone_number=alert.recipient_phone,
            message=alert.message,
        )

        provider = result.provider
        dispatch_status = result.status
        message = result.message

    except Exception as exc:
        provider = sms_provider.name
        dispatch_status = "FAILED"
        message = f"SMS provider error: {exc}"

    return _persist_result(
        db=db,
        emergency_event_id=emergency_event_id,
        alert=alert,
        channel="sms",
        provider=provider,
        dispatch_status=dispatch_status,
        message=message,
    )


def dispatch_voice_call(
    alert: EmergencyAlert,
    db: Session,
    emergency_event_id: int,
) -> AlertDispatchResult:

    try:
        result = voice_provider.call(
            phone_number=alert.recipient_phone,
            message=alert.message,
        )

        provider = result.provider
        dispatch_status = result.status
        message = result.message

    except Exception as exc:
        provider = voice_provider.name
        dispatch_status = "FAILED"
        message = f"Voice provider error: {exc}"

    return _persist_result(
        db=db,
        emergency_event_id=emergency_event_id,
        alert=alert,
        channel="voice_call",
        provider=provider,
        dispatch_status=dispatch_status,
        message=message,
    )


def dispatch_push_notification(
    alert: EmergencyAlert,
    db: Session,
    emergency_event_id: int,
) -> AlertDispatchResult:

    try:
        result = push_provider.send(
            recipient_name=alert.recipient_name,
            message=alert.message,
        )

        provider = result.provider
        dispatch_status = result.status
        message = result.message

    except Exception as exc:
        provider = push_provider.name
        dispatch_status = "FAILED"
        message = f"Push provider error: {exc}"

    return _persist_result(
        db=db,
        emergency_event_id=emergency_event_id,
        alert=alert,
        channel="push_notification",
        provider=provider,
        dispatch_status=dispatch_status,
        message=message,
    )


def _dispatch_with_claim(
    alert: EmergencyAlert,
    db: Session,
    emergency_event_id: int,
    channel: str,
    dispatch_function: Callable[
        [EmergencyAlert, Session, int],
        AlertDispatchResult,
    ],
) -> AlertDispatchResult | None:
    """
    Dispatch one channel only after acquiring its event-recipient claim.

    A duplicate or currently active claim returns None.
    Failed provider attempts remain retryable.
    """

    recipient_key = create_recipient_key(
        recipient_type=alert.recipient_type,
        recipient_phone=alert.recipient_phone,
        recipient_name=alert.recipient_name,
    )

    claim = claim_dispatch(
        db=db,
        emergency_event_id=emergency_event_id,
        recipient_key=recipient_key,
        channel=channel,
    )

    if claim is None:
        return None

    try:
        result = dispatch_function(
            alert=alert,
            db=db,
            emergency_event_id=emergency_event_id,
        )

    except Exception as exc:
        # A persistence or unexpected dispatch error must not leave
        # the claim permanently IN_PROGRESS.
        try:
            fail_dispatch_claim(
                db=db,
                claim_id=claim.id,
                error_message=f"Dispatch processing error: {exc}",
            )
        except Exception:
            db.rollback()

        raise

    if result.status == "FAILED":
        fail_dispatch_claim(
            db=db,
            claim_id=claim.id,
            error_message=result.message,
        )
    else:
        complete_dispatch_claim(
            db=db,
            claim_id=claim.id,
        )

    return result


def dispatch_alert(
    alert: EmergencyAlert,
    db: Session,
    emergency_event_id: int,
) -> list[AlertDispatchResult]:

    results = []

    channel_dispatchers = (
        ("sms", dispatch_sms),
        ("voice_call", dispatch_voice_call),
        ("push_notification", dispatch_push_notification),
    )

    for channel, dispatch_function in channel_dispatchers:
        result = _dispatch_with_claim(
            alert=alert,
            db=db,
            emergency_event_id=emergency_event_id,
            channel=channel,
            dispatch_function=dispatch_function,
        )

        if result is not None:
            results.append(result)

    return results


def dispatch_emergency_alerts(
    alerts: list[EmergencyAlert],
    db: Session,
    emergency_event_id: int,
) -> list[AlertDispatchResult]:

    results = []

    for alert in alerts:
        results.extend(
            dispatch_alert(
                alert=alert,
                db=db,
                emergency_event_id=emergency_event_id,
            )
        )

    return results
