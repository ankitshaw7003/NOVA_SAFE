from dataclasses import dataclass


@dataclass
class PushProviderResult:
    status: str
    provider: str
    recipient_name: str
    message: str


class PushNotificationProvider:
    name = "mock_push_provider"

    def send(
        self,
        recipient_name: str,
        message: str,
    ) -> PushProviderResult:
        return PushProviderResult(
            status="prepared",
            provider=self.name,
            recipient_name=recipient_name,
            message=message,
        )
