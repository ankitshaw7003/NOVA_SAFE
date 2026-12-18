from dataclasses import dataclass
from datetime import datetime, timezone

from firebase_admin import exceptions as firebase_exceptions
from firebase_admin import messaging
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notification_outbox import NotificationOutbox
from app.models.push_delivery_ledger import PushDeliveryLedger
from app.models.user_device import UserDevice
from app.services.firebase_service import (
    FirebaseConfigurationError,
    get_firebase_app,
)


class PushProviderPermanentError(RuntimeError):
    """A push delivery failure that should not be retried automatically."""


class PushProviderRetryableError(RuntimeError):
    """A temporary push delivery failure that can be retried."""


@dataclass
class PushProviderResult:
    status: str
    provider: str
    recipient_name: str
    message: str
    provider_message_id: str | None = None
    success_count: int = 0
    failure_count: int = 0


PERMANENT_FIREBASE_ERRORS = (
    firebase_exceptions.InvalidArgumentError,
    firebase_exceptions.FailedPreconditionError,
    firebase_exceptions.OutOfRangeError,
    firebase_exceptions.UnauthenticatedError,
    firebase_exceptions.PermissionDeniedError,
)

RETRYABLE_FIREBASE_ERRORS = (
    firebase_exceptions.ResourceExhaustedError,
    firebase_exceptions.UnavailableError,
    firebase_exceptions.InternalError,
    firebase_exceptions.DeadlineExceededError,
    firebase_exceptions.AbortedError,
)


def _raise_classified_firebase_error(exc: Exception) -> None:
    """Convert Firebase exceptions into safe application-level errors."""

    if isinstance(exc, PERMANENT_FIREBASE_ERRORS):
        raise PushProviderPermanentError(
            "Firebase permanently rejected the push delivery request."
        ) from exc

    if isinstance(exc, RETRYABLE_FIREBASE_ERRORS):
        raise PushProviderRetryableError(
            "Firebase temporarily could not process the push delivery request."
        ) from exc

    if isinstance(exc, firebase_exceptions.FirebaseError):
        raise PushProviderRetryableError(
            "Firebase reported an unclassified provider failure."
        ) from exc

    raise PushProviderRetryableError(
        "Firebase push delivery request failed."
    ) from exc


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_active_lease(
    db: Session,
    outbox_job_id: int,
    lease_token: str,
) -> None:
    """Ensure the current worker still owns the outbox job."""

    job = db.get(NotificationOutbox, outbox_job_id)

    if job is None or job.lease_token != lease_token:
        raise PushProviderRetryableError(
            "Push delivery lease ownership was lost."
        )

    lease_expires_at = job.lease_expires_at

    if lease_expires_at is None:
        raise PushProviderRetryableError(
            "Push delivery job has no lease expiration."
        )

    if lease_expires_at.tzinfo is None:
        lease_expires_at = lease_expires_at.replace(
            tzinfo=timezone.utc
        )

    if lease_expires_at <= _utc_now():
        raise PushProviderRetryableError(
            "Push delivery lease expired before progress was recorded."
        )


def _load_accepted_device_ids(
    db: Session,
    outbox_job_id: int,
) -> set[int]:
    """Return devices already confirmed accepted for this outbox job."""

    return set(
        db.scalars(
            select(PushDeliveryLedger.user_device_id).where(
                PushDeliveryLedger.outbox_job_id == outbox_job_id,
                PushDeliveryLedger.status == "ACCEPTED",
            )
        ).all()
    )


def _record_device_result(
    db: Session,
    outbox_job_id: int,
    lease_token: str,
    device: UserDevice,
    accepted: bool,
    provider_message_id: str | None = None,
) -> None:
    """Record a device result without committing the transaction."""

    _validate_active_lease(
        db=db,
        outbox_job_id=outbox_job_id,
        lease_token=lease_token,
    )

    ledger = db.scalar(
        select(PushDeliveryLedger).where(
            PushDeliveryLedger.outbox_job_id == outbox_job_id,
            PushDeliveryLedger.user_device_id == device.id,
        )
    )

    if ledger is None:
        ledger = PushDeliveryLedger(
            outbox_job_id=outbox_job_id,
            user_device_id=device.id,
            status="PENDING",
        )
        db.add(ledger)

    if accepted:
        ledger.status = "ACCEPTED"
        ledger.provider_message_id = provider_message_id
        ledger.accepted_at = _utc_now()
    else:
        ledger.status = "FAILED"
        ledger.provider_message_id = None
        ledger.accepted_at = None

    db.flush()


def _validate_batch_response(
    response: object,
    expected_count: int,
) -> list:
    """Validate Firebase batch structure before recording outcomes."""

    if response is None:
        raise PushProviderRetryableError(
            "Firebase returned an empty batch response."
        )

    responses = getattr(response, "responses", None)

    if not isinstance(responses, (list, tuple)):
        raise PushProviderRetryableError(
            "Firebase returned a malformed batch response."
        )

    if len(responses) != expected_count:
        raise PushProviderRetryableError(
            "Firebase returned an unexpected response count."
        )

    for item_response in responses:
        if item_response is None:
            raise PushProviderRetryableError(
                "Firebase returned an empty device response."
            )

        item_success = getattr(item_response, "success", None)

        if not isinstance(item_success, bool):
            raise PushProviderRetryableError(
                "Firebase returned a malformed device response."
            )

    return list(responses)


def _partial_batch_failure_result(
    exc: Exception,
    recipient_name: str,
    success_count: int,
    failure_count: int,
) -> PushProviderResult:
    """
    Convert a later-batch failure into a result when earlier batch
    acceptances have already been recorded in the current transaction.
    """

    if isinstance(exc, PERMANENT_FIREBASE_ERRORS):
        return PushProviderResult(
            status="failed",
            provider="firebase_fcm",
            recipient_name=recipient_name,
            message=(
                "Firebase permanently rejected a later delivery batch. "
                "Previously confirmed acceptances are retained."
            ),
            success_count=success_count,
            failure_count=failure_count,
        )

    return PushProviderResult(
        status="retry",
        provider="firebase_fcm",
        recipient_name=recipient_name,
        message=(
            "A later Firebase delivery batch failed. "
            "Previously confirmed acceptances are retained and "
            "will be skipped on retry."
        ),
        success_count=success_count,
        failure_count=failure_count,
    )


class PushNotificationProvider:
    name = "firebase_fcm"
    MAX_BATCH_SIZE = 500

    def send(
        self,
        db: Session,
        user_id: int,
        event_id: int,
        recipient_name: str,
        message: str,
        outbox_job_id: int,
        lease_token: str,
    ) -> PushProviderResult:
        """
        Send notifications to active devices belonging to the SOS user.

        Confirmed Firebase acceptances are stored in the delivery ledger.
        The outbox dispatcher owns transaction completion.
        This provider never commits the database transaction.
        """

        try:
            app = get_firebase_app()
        except FirebaseConfigurationError as exc:
            raise PushProviderPermanentError(
                "Firebase is disabled or incorrectly configured."
            ) from exc

        _validate_active_lease(
            db=db,
            outbox_job_id=outbox_job_id,
            lease_token=lease_token,
        )

        devices = list(
            db.scalars(
                select(UserDevice).where(
                    UserDevice.user_id == user_id,
                    UserDevice.is_active.is_(True),
                )
            ).all()
        )

        if not devices:
            return PushProviderResult(
                status="retry",
                provider=self.name,
                recipient_name=recipient_name,
                message="No active registered devices were found.",
            )

        accepted_device_ids = _load_accepted_device_ids(
            db=db,
            outbox_job_id=outbox_job_id,
        )

        pending_devices = [
            device
            for device in devices
            if device.id not in accepted_device_ids
        ]

        if not pending_devices:
            return PushProviderResult(
                status="sent",
                provider=self.name,
                recipient_name=recipient_name,
                message=(
                    "All registered devices were already accepted "
                    "by Firebase for this outbox job."
                ),
                success_count=len(accepted_device_ids),
            )

        success_count = len(accepted_device_ids)
        failure_count = 0
        confirmed_this_attempt = 0
        invalid_device_ids = []
        transient_failure = False
        permanent_failure = False

        for start in range(
            0,
            len(pending_devices),
            self.MAX_BATCH_SIZE,
        ):
            _validate_active_lease(
                db=db,
                outbox_job_id=outbox_job_id,
                lease_token=lease_token,
            )

            batch = pending_devices[
                start:start + self.MAX_BATCH_SIZE
            ]

            messages = [
                messaging.Message(
                    notification=messaging.Notification(
                        title="NOVA SAFE Emergency Alert",
                        body=message,
                    ),
                    fid=device.fcm_token,
                )
                for device in batch
            ]

            try:
                response = messaging.send_each(
                    messages,
                    app=app,
                )

                responses = _validate_batch_response(
                    response=response,
                    expected_count=len(batch),
                )

            except Exception as exc:
                if confirmed_this_attempt > 0:
                    return _partial_batch_failure_result(
                        exc=exc,
                        recipient_name=recipient_name,
                        success_count=success_count,
                        failure_count=failure_count,
                    )

                if isinstance(exc, PushProviderRetryableError):
                    raise

                _raise_classified_firebase_error(exc)

            for device, item_response in zip(batch, responses):
                if item_response.success:
                    provider_message_id = getattr(
                        item_response,
                        "message_id",
                        None,
                    )

                    _record_device_result(
                        db=db,
                        outbox_job_id=outbox_job_id,
                        lease_token=lease_token,
                        device=device,
                        accepted=True,
                        provider_message_id=provider_message_id,
                    )

                    accepted_device_ids.add(device.id)
                    success_count += 1
                    confirmed_this_attempt += 1
                    continue

                failure_count += 1

                error = getattr(
                    item_response,
                    "exception",
                    None,
                )

                _record_device_result(
                    db=db,
                    outbox_job_id=outbox_job_id,
                    lease_token=lease_token,
                    device=device,
                    accepted=False,
                )

                if isinstance(error, messaging.UnregisteredError):
                    invalid_device_ids.append(device.id)
                    continue

                if isinstance(error, PERMANENT_FIREBASE_ERRORS):
                    permanent_failure = True
                    continue

                transient_failure = True

        if invalid_device_ids:
            now = _utc_now()

            invalid_devices = list(
                db.scalars(
                    select(UserDevice).where(
                        UserDevice.id.in_(invalid_device_ids),
                        UserDevice.user_id == user_id,
                    )
                ).all()
            )

            for device in invalid_devices:
                device.is_active = False
                device.updated_at = now

            db.flush()

        if transient_failure:
            return PushProviderResult(
                status="retry",
                provider=self.name,
                recipient_name=recipient_name,
                message=(
                    "One or more device notifications failed temporarily. "
                    "Confirmed accepted devices will be skipped on retry."
                ),
                success_count=success_count,
                failure_count=failure_count,
            )

        if permanent_failure:
            return PushProviderResult(
                status="failed",
                provider=self.name,
                recipient_name=recipient_name,
                message=(
                    "Firebase permanently rejected one or more "
                    "device notifications. Manual investigation is required."
                ),
                success_count=success_count,
                failure_count=failure_count,
            )

        if success_count == 0 and failure_count > 0:
            return PushProviderResult(
                status="failed",
                provider=self.name,
                recipient_name=recipient_name,
                message="All registered device tokens were invalid.",
                success_count=success_count,
                failure_count=failure_count,
            )

        return PushProviderResult(
            status="sent",
            provider=self.name,
            recipient_name=recipient_name,
            message="Push notification accepted by Firebase.",
            success_count=success_count,
            failure_count=failure_count,
        )
