from dataclasses import dataclass


@dataclass
class SMSProviderResult:
    status: str
    provider: str
    recipient_phone: str
    message: str


class SMSProvider:
    name = "mock_sms_provider"

    def send(
        self,
        phone_number: str,
        message: str,
    ) -> SMSProviderResult:
        return SMSProviderResult(
            status="prepared",
            provider=self.name,
            recipient_phone=phone_number,
            message=message,
        )

