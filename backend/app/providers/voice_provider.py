from dataclasses import dataclass


@dataclass
class VoiceProviderResult:
    status: str
    provider: str
    recipient_phone: str
    message: str


class VoiceProvider:
    name = "mock_voice_provider"

    def call(
        self,
        phone_number: str,
        message: str,
    ) -> VoiceProviderResult:
        return VoiceProviderResult(
            status="prepared",
            provider=self.name,
            recipient_phone=phone_number,
            message=message,
        )
