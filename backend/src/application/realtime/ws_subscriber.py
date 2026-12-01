from typing import Any
from uuid import UUID

from src.application.realtime.connection_manager import ConnectionManager
from src.domain.events.bus import EventBus
from src.domain.events.events import ActuatorStateChanged, AlertCreated, ReadingCreated


def _id(value: UUID | None) -> str | None:
    return str(value) if value is not None else None


class DashboardSubscriber:
    """Forwards bus events to dashboard browsers. Decides nothing and stores nothing."""

    def __init__(self, manager: ConnectionManager) -> None:
        self._manager = manager

    def on_reading(self, event: ReadingCreated) -> None:
        self._send("reading.created", {
            "device_id": _id(event.device_id),
            "value": event.value,
            "unit": event.unit,
            "source": event.source,
            "recorded_at": event.recorded_at.isoformat(),
            "location_id": _id(event.location_id),
            "zone_id": _id(event.zone_id),
        })

    def on_state(self, event: ActuatorStateChanged) -> None:
        self._send("actuator.state_changed", {
            "device_id": _id(event.device_id),
            "previous_state": event.previous_state,
            "state": event.state,
            "location_id": _id(event.location_id),
            "zone_id": _id(event.zone_id),
        })

    def on_alert(self, event: AlertCreated) -> None:
        self._send("alert.created", {
            "id": _id(event.alert_id),
            "device_id": _id(event.device_id),
            "location_id": _id(event.location_id),
            "zone_id": _id(event.zone_id),
            "severity": event.severity,
            "event_type": event.alert_type,
            "message": event.message,
        })

    def _send(self, frame_type: str, payload: dict[str, Any]) -> None:
        self._manager.broadcast_threadsafe({"type": frame_type, "payload": payload})


def subscribe_dashboard(bus: EventBus, manager: ConnectionManager) -> None:
    subscriber = DashboardSubscriber(manager)
    bus.subscribe(ReadingCreated, subscriber.on_reading)
    bus.subscribe(ActuatorStateChanged, subscriber.on_state)
    bus.subscribe(AlertCreated, subscriber.on_alert)