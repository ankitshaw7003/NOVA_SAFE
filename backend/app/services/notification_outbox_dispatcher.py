from dataclasses import dataclass
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.providers.push_provider import PushNotificationProvider
from app.providers.sms_provider import SMSProvider
from app.providers.voice_provider import VoiceProvider

from app.services.notification_outbox_worker import (
    claim_next_job,
    mark_job_failed,
    mark_job_sent,
    schedule_job_retry,
)


sms_provider = SMSProvider()
voice_provider = VoiceProvider()
push_provider = PushNotificationProvider()


@dataclass
class OutboxProcessResult:
    job_id: int
    channel: str
    status: str
    provider: str | None = None
    error: str | None = None


def _call_provider(job: Any) -> Any:
    """Call the mock provider matching the notification channel."""

    if job.channel == "sms":
        if not job.recipient_phone:
            raise ValueError(
                "SMS job has no recipient phone number."
            )

        return sms_provider.send(
            phone_number=job.recipient_phone,
            message=job.message,
        )

    if job.channel == "voice_call":
        if not job.recipient_phone:
            raise ValueError(
                "Voice job has no recipient phone number."
            )

        return voice_provider.call(
            phone_number=job.recipient_phone,
            message=job.message,
        )

    if job.channel == "push_notification":
        return push_provider.send(
            recipient_name=job.recipient_name,
            message=job.message,
        )

    raise ValueError(
        f"Unsupported notification channel: {job.channel}"
    )


def process_next_job(
    db: Session,
    lease_seconds: int = 120,
) -> OutboxProcessResult | None:
    """
    Claim and process one notification job.

    All completion transitions require the exact lease token
    assigned during the current claim.

    Database persistence errors are rolled back and propagated.
    They must never be treated as ordinary provider failures.
    """

    job = claim_next_job(
        db=db,
        lease_seconds=lease_seconds,
    )

    if job is None:
        return None

    job_id = job.id
    channel = job.channel
    lease_token = job.lease_token

    if not lease_token:
        return OutboxProcessResult(
            job_id=job_id,
            channel=channel,
            status="LEASE_LOST",
            error="Claimed job has no ownership token.",
        )

    try:
        provider_result = _call_provider(job)

        provider_name = getattr(
            provider_result,
            "provider",
            None,
        )

        provider_status = str(
            getattr(provider_result, "status", "")
        ).strip().lower()

        provider_message = str(
            getattr(provider_result, "message", "")
        )

        provider_message_id = getattr(
            provider_result,
            "provider_message_id",
            None,
        )

        successful_statuses = {
            "prepared",
            "sent",
            "accepted",
            "success",
        }

        if provider_status in successful_statuses:
            if not provider_name:
                raise ValueError(
                    "Provider returned no provider name."
                )

            updated = mark_job_sent(
                db=db,
                job_id=job_id,
                provider=provider_name,
                provider_message_id=provider_message_id,
                lease_token=lease_token,
            )

            if not updated:
                return OutboxProcessResult(
                    job_id=job_id,
                    channel=channel,
                    status="LEASE_LOST",
                    provider=provider_name,
                    error="Worker no longer owns this job.",
                )

            return OutboxProcessResult(
                job_id=job_id,
                channel=channel,
                status="SENT",
                provider=provider_name,
            )

        error = (
            provider_message
            or (
                "Provider returned unsuccessful status: "
                f"{provider_status or 'unknown'}"
            )
        )

        updated = schedule_job_retry(
            db=db,
            job_id=job_id,
            error_message=error,
            lease_token=lease_token,
        )

        return OutboxProcessResult(
            job_id=job_id,
            channel=channel,
            status="RETRY" if updated else "LEASE_LOST",
            provider=provider_name,
            error=error,
        )

    except ValueError as exc:
        db.rollback()

        updated = mark_job_failed(
            db=db,
            job_id=job_id,
            error_message=str(exc),
            lease_token=lease_token,
        )

        return OutboxProcessResult(
            job_id=job_id,
            channel=channel,
            status="FAILED" if updated else "LEASE_LOST",
            error=str(exc),
        )

    except SQLAlchemyError:
        db.rollback()
        raise

    except Exception as exc:
        db.rollback()

        error = f"Provider processing error: {exc}"

        updated = schedule_job_retry(
            db=db,
            job_id=job_id,
            error_message=error,
            lease_token=lease_token,
        )

        return OutboxProcessResult(
            job_id=job_id,
            channel=channel,
            status="RETRY" if updated else "LEASE_LOST",
            error=error,
        )
