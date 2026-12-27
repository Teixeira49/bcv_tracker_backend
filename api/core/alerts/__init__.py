"""Sistema extensible de alertas de error."""

from api.core.alerts.channels import (
    AlertChannel,
    ResendEmailAlertChannel,
    TelegramAlertChannel,
)
from api.core.alerts.dispatcher import AlertDispatcher, alert_dispatcher, dispatch_alert
from api.core.alerts.logging_handler import AlertLoggingHandler
from api.core.alerts.models import SEVERITY_RANK, AlertEvent

__all__ = [
    "AlertChannel",
    "AlertDispatcher",
    "AlertEvent",
    "AlertLoggingHandler",
    "ResendEmailAlertChannel",
    "SEVERITY_RANK",
    "TelegramAlertChannel",
    "alert_dispatcher",
    "dispatch_alert",
]
