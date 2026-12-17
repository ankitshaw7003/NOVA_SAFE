from app.providers.push_provider import (
    PushNotificationProvider,
    PushProviderPermanentError,
    PushProviderRetryableError,
)
import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.emergency_event import EmergencyEventRecord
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


def _sos_user_recipient_key(user_id: int) -> str:
    raw_value = f"sos_user:{user_id}"

    return hashlib.sha256(
        raw_value.encode("utf-8")
    ).hexdigest()


def _call_provider(
    job: Any,
    db: Session | None = None,
) -> Any:
    """Call the provider matching the notification channel."""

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
        if db is None:
            raise ValueError(
                "Database session is required for push delivery."
            )

        if job.recipient_type != "sos_user":
            raise ValueError(
                "Push jobs must target the authenticated SOS user."
            )

        event = db.get(
            EmergencyEventRecord,
            job.emergency_event_id,
        )

        if event is None or event.user_id is None:
            raise ValueError(
                "Push job has no valid authenticated SOS user."
            )

        expected_recipient_key = _sos_user_recipient_key(
            event.user_id
        )

        if job.recipient_key != expected_recipient_key:
            raise ValueError(
                "Push job recipient does not match the SOS event owner."
            )

        return push_provider.send(
            db=db,
            user_id=event.user_id,
            event_id=event.id,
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

    Completion transitions require the exact lease token assigned
    during the current claim.

    Database persistence errors are rolled back and propagated.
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
        if channel == "push_notification":
            provider_result = _call_provider(
                job,
                db=db,
            )
        else:
            # Preserve the one-argument call contract for SMS and voice.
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

        if provider_status == "failed":
            error = (
                provider_message
                or "Provider permanently rejected the notification."
            )

            # Do not roll back here. The provider may have flushed
            # invalid-token deactivations. mark_job_failed commits
            # those changes with the FAILED job transition.
            updated = mark_job_failed(
                db=db,
                job_id=job_id,
                error_message=error,
                lease_token=lease_token,
            )

            return OutboxProcessResult(
                job_id=job_id,
                channel=channel,
                status="FAILED" if updated else "LEASE_LOST",
                provider=provider_name,
                error=error,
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

        # schedule_job_retry commits any pending invalid-token cleanup
        # together with the RETRY transition.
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
    except PushProviderPermanentError as exc:
        db.rollback()

        error = str(exc)

        updated = mark_job_failed(
            db=db,
            job_id=job_id,
            error_message=error,
            lease_token=lease_token,
        )

        return OutboxProcessResult(
            job_id=job_id,
            channel=channel,
            status="FAILED" if updated else "LEASE_LOST",
            provider="firebase_fcm" if channel == "push_notification" else None,
            error=error,
        )
    except PushProviderRetryableError:
        db.rollback()

        error = "Firebase temporary delivery failure."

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
            provider="firebase_fcm" if channel == "push_notification" else None,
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

    except Exception:
        db.rollback()

        # Do not expose raw provider exception details.
        error = "Provider processing error."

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
