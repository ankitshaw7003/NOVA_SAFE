from dataclasses import dataclass

from backend.app.providers.push_provider import PushNotificationProvider
from backend.app.providers.sms_provider import SMSProvider
from backend.app.providers.voice_provider import VoiceProvider
from backend.app.services.emergency_alert_service import EmergencyAlert


@dataclass
class AlertDispatchResult:
    recipient_name: str
    recipient_phone: str
    channel: str
    priority: str
    status: str
    provider: str
    message: str


sms_provider = SMSProvider()
voice_provider = VoiceProvider()
push_provider = PushNotificationProvider()


def dispatch_sms(alert: EmergencyAlert) -> AlertDispatchResult:
    result = sms_provider.send(
        phone_number=alert.recipient_phone,
        message=alert.message,
    )

    return AlertDispatchResult(
        recipient_name=alert.recipient_name,
        recipient_phone=alert.recipient_phone,
        channel="sms",
        priority=alert.priority,
        status=result.status,
        provider=result.provider,
        message=result.message,
    )


def dispatch_voice_call(alert: EmergencyAlert) -> AlertDispatchResult:
    result = voice_provider.call(
        phone_number=alert.recipient_phone,
        message=alert.message,
    )

    return AlertDispatchResult(
        recipient_name=alert.recipient_name,
        recipient_phone=alert.recipient_phone,
        channel="voice_call",
        priority=alert.priority,
        status=result.status,
        provider=result.provider,
        message=result.message,
    )


def dispatch_push_notification(
    alert: EmergencyAlert,
) -> AlertDispatchResult:
    result = push_provider.send(
        recipient_name=alert.recipient_name,
        message=alert.message,
    )

    return AlertDispatchResult(
        recipient_name=alert.recipient_name,
        recipient_phone=alert.recipient_phone,
        channel="push_notification",
        priority=alert.priority,
        status=result.status,
        provider=result.provider,
        message=result.message,
    )


def dispatch_alert(
    alert: EmergencyAlert,
) -> list[AlertDispatchResult]:
    results = []

    results.append(dispatch_sms(alert))
    results.append(dispatch_voice_call(alert))
    results.append(dispatch_push_notification(alert))

    return results


def dispatch_emergency_alerts(
    alerts: list[EmergencyAlert],
) -> list[AlertDispatchResult]:
    results = []

    for alert in alerts:
        results.extend(dispatch_alert(alert))

    return results
