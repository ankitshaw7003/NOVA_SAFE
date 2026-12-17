from dataclasses import dataclass
from datetime import datetime, timezone

from firebase_admin import exceptions as firebase_exceptions
from firebase_admin import messaging
from sqlalchemy import select
from sqlalchemy.orm import Session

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
    ) -> PushProviderResult:
        """
        Send a push notification to all active devices belonging
        to the authenticated SOS user.

        The outbox dispatcher owns transaction completion.
        This provider never commits the database transaction.
        """

        try:
            app = get_firebase_app()
        except FirebaseConfigurationError as exc:
            raise PushProviderPermanentError(
                "Firebase is disabled or incorrectly configured."
            ) from exc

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

        success_count = 0
        failure_count = 0
        invalid_device_ids = []
        transient_failure = False
        permanent_failure = False

        for start in range(0, len(devices), self.MAX_BATCH_SIZE):
            batch = devices[start:start + self.MAX_BATCH_SIZE]

            messages = [
                messaging.Message(
                    notification=messaging.Notification(
                        title="NOVA SAFE Emergency Alert",
                        body=message,
                    ),
                    token=device.fcm_token,
                )
                for device in batch
            ]

            try:
                response = messaging.send_each(
                    messages,
                    app=app,
                )
            except Exception as exc:
                _raise_classified_firebase_error(exc)

            # Validate the batch response before accessing its contents.
            # Malformed provider data must be retried, not crash dispatch.
            if response is None:
                raise PushProviderRetryableError(
                    "Firebase returned an empty batch response."
                )

            responses = getattr(response, "responses", None)

            if not isinstance(responses, (list, tuple)):
                raise PushProviderRetryableError(
                    "Firebase returned a malformed batch response."
                )

            if len(responses) != len(batch):
                raise PushProviderRetryableError(
                    "Firebase returned an unexpected response count."
                )

            for device, item_response in zip(batch, responses):
                if item_response is None:
                    raise PushProviderRetryableError(
                        "Firebase returned an empty device response."
                    )

                item_success = getattr(item_response, "success", None)

                if not isinstance(item_success, bool):
                    raise PushProviderRetryableError(
                        "Firebase returned a malformed device response."
                    )

                if item_success:
                    success_count += 1
                    continue

                failure_count += 1
                error = getattr(item_response, "exception", None)

                if isinstance(error, messaging.UnregisteredError):
                    invalid_device_ids.append(device.id)
                    continue

                if isinstance(error, PERMANENT_FIREBASE_ERRORS):
                    permanent_failure = True
                    continue

                # Unknown or missing item-level errors are transient by
                # default so they are not silently treated as permanent.
                transient_failure = True

        if invalid_device_ids:
            now = datetime.now(timezone.utc)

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

            # Flush only. The dispatcher owns the transaction.
            db.flush()

        # IMPORTANT:
        # A temporary failure takes priority over a permanent failure.
        # This prevents temporary failures from being silently discarded.
        if transient_failure:
            return PushProviderResult(
                status="retry",
                provider=self.name,
                recipient_name=recipient_name,
                message=(
                    "One or more device notifications failed temporarily."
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
