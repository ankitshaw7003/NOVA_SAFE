from dataclasses import dataclass


@dataclass
class LegacyMockPushProviderResult:
    status: str
    provider: str
    recipient_name: str
    message: str


class LegacyMockPushNotificationProvider:
    """
    Compatibility-only mock provider for the legacy direct-dispatch
    service.

    This provider does not send Firebase notifications and must not
    be used for production device delivery.
    """

    name = "mock_push_provider"

    def send(
        self,
        recipient_name: str,
        message: str,
    ) -> LegacyMockPushProviderResult:
        return LegacyMockPushProviderResult(
            status="prepared",
            provider=self.name,
            recipient_name=recipient_name,
            message=message,
        )
