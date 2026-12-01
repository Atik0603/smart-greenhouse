from functools import lru_cache

from src.application.alerts.subscribers import (
    AlertPersistenceSubscriber,
    MoistureThresholdSubscriber,
    SessionFactory,
)
from src.domain.events.bus import EventBus
from src.domain.events.events import (
    ActuatorStateChanged,
    CommandFailed,
    ReadingCreated,
    ThresholdCrossed,
)
from src.infrastructure.db import SessionLocal

from src.application.realtime.connection_manager import ConnectionManager
from src.application.realtime.ws_subscriber import subscribe_dashboard


def build_event_bus(session_factory: SessionFactory = SessionLocal) -> EventBus:
    """Create a bus and subscribe every handler, in a fixed order."""
    bus = EventBus()
    threshold = MoistureThresholdSubscriber(bus, session_factory)
    alerts = AlertPersistenceSubscriber(bus, session_factory)

    bus.subscribe(ReadingCreated, threshold.on_reading)
    bus.subscribe(ThresholdCrossed, alerts.on_threshold)
    bus.subscribe(CommandFailed, alerts.on_command)
    bus.subscribe(ActuatorStateChanged, alerts.on_state)
    return bus


@lru_cache(maxsize=1)
def get_connection_manager() -> ConnectionManager:
    """The single set of dashboard sockets for this process."""
    return ConnectionManager()


@lru_cache(maxsize=1)
def get_event_bus() -> EventBus:
    """The single application-wide bus: alert subscribers, then the dashboard socket."""
    bus = build_event_bus()
    subscribe_dashboard(bus, get_connection_manager())
    return bus