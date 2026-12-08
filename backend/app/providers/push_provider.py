
from dataclasses import dataclass
from datetime import datetime, timezone

from firebase_admin import messaging
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user_device import UserDevice
from app.services.firebase_service import get_firebase_app


@dataclass
class PushProviderResult:
    status: str
    provider: str
    recipient_name: str
    message: str
    provider_message_id: str | None = None
    success_count: int = 0
    failure_count: int = 0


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
        Send an emergency notification to active devices
        belonging to the authenticated SOS user.

        Emergency-contact devices are deliberately excluded.

        This provider never commits the database transaction.
        The outbox dispatcher owns transaction completion.
        """

        app = get_firebase_app()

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
                message="No active registered devices for the SOS user.",
            )

        success_count = 0
        failure_count = 0
        invalid_device_ids = []
        transient_failure = False

        for start in range(0, len(devices), self.MAX_BATCH_SIZE):
            batch = devices[start:start + self.MAX_BATCH_SIZE]

            messages = [
                messaging.Message(
                    notification=messaging.Notification(
                        title="NOVA SAFE Emergency Alert",
                        body=message,
                    ),
                    data={
                        "type": "emergency_alert",
                        "event_id": str(event_id),
                    },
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
                raise RuntimeError(
                    "Firebase push delivery request failed."
                ) from exc

            if len(response.responses) != len(batch):
                raise RuntimeError(
                    "Firebase returned an unexpected response count."
                )

            for device, send_response in zip(
                batch,
                response.responses,
            ):
                if send_response.success:
                    success_count += 1
                    continue

                failure_count += 1
                error = send_response.exception

                if isinstance(error, messaging.UnregisteredError):
                    invalid_device_ids.append(device.id)
                else:
                    transient_failure = True

        if invalid_device_ids:
            now = datetime.now(timezone.utc)

            invalid_devices = list(
                db.scalars(
                    select(UserDevice).where(
                        UserDevice.id.in_(invalid_device_ids),
                        UserDevice.user_id == user_id,
                        UserDevice.is_active.is_(True),
                    )
                ).all()
            )

            for device in invalid_devices:
                device.is_active = False
                device.updated_at = now

            # Flush changes without committing. The dispatcher
            # commits them with the corresponding outbox transition.
            db.flush()

        if transient_failure:
            return PushProviderResult(
                status="retry",
                provider=self.name,
                recipient_name=recipient_name,
                message=(
                    "Firebase reported temporary delivery failures. "
                    f"Successful devices: {success_count}; "
                    f"failed devices: {failure_count}."
                ),
                success_count=success_count,
                failure_count=failure_count,
            )

        if success_count == 0:
            return PushProviderResult(
                status="failed",
                provider=self.name,
                recipient_name=recipient_name,
                message=(
                    "All registered devices rejected the emergency "
                    "notification because their registration tokens "
                    "are invalid."
                ),
                success_count=success_count,
                failure_count=failure_count,
            )

        return PushProviderResult(
            status="sent",
            provider=self.name,
            recipient_name=recipient_name,
            message="Firebase accepted the emergency push notification.",
            success_count=success_count,
            failure_count=failure_count,
        )
