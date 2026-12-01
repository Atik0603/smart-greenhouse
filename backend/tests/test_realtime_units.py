"""Phase 12 unit tests: no database, no broker, no network."""
import asyncio
import uuid
from datetime import datetime, timezone

import pytest

from src.application.realtime.connection_manager import ConnectionManager
from src.application.realtime.ws_subscriber import subscribe_dashboard
from src.domain.devices.entity import Device
from src.domain.events.bus import EventBus
from src.domain.events.events import ActuatorStateChanged, AlertCreated, ReadingCreated
from src.domain.sensors.ports import SensorReadError
from src.domain.sensors.reading import Reading
from src.infrastructure.adapters.sensors.mqtt import MqttSensorAdapter
from src.infrastructure.mqtt.bridge import MqttBridge
from src.infrastructure.mqtt.topics import config_topic, parse_reading_topic, reading_topic
from src.interfaces.mqtt_runner import publish_sampling_config

DEVICE = uuid.uuid4()
ZONE = uuid.uuid4()
LOCATION = uuid.uuid4()
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


# --- WebSocket subscriber: bus events become JSON frames ---------------------

class RecordingManager:
    """Stands in for ConnectionManager: records what would be broadcast."""

    def __init__(self):
        self.sent = []

    def broadcast_threadsafe(self, message):
        self.sent.append(message)


@pytest.fixture
def dashboard():
    bus, manager = EventBus(), RecordingManager()
    subscribe_dashboard(bus, manager)
    return bus, manager


def test_reading_created_becomes_a_json_safe_frame(dashboard):
    bus, manager = dashboard
    bus.publish(ReadingCreated(DEVICE, 0.33, "vwc", "http", NOW, LOCATION, ZONE))

    [frame] = manager.sent
    assert frame["type"] == "reading.created"
    assert frame["payload"] == {
        "device_id": str(DEVICE), "value": 0.33, "unit": "vwc", "source": "http",
        "recorded_at": NOW.isoformat(), "location_id": str(LOCATION), "zone_id": str(ZONE),
    }


def test_unassigned_reading_sends_null_ids(dashboard):
    bus, manager = dashboard
    bus.publish(ReadingCreated(DEVICE, 0.4, "vwc", "mqtt", NOW, None, None))
    assert manager.sent[0]["payload"]["location_id"] is None
    assert manager.sent[0]["payload"]["zone_id"] is None


def test_state_change_and_alert_frames(dashboard):
    bus, manager = dashboard
    bus.publish(ActuatorStateChanged(DEVICE, LOCATION, ZONE, "idle", "running"))
    bus.publish(AlertCreated(uuid.uuid4(), DEVICE, LOCATION, ZONE, "warning", "threshold.crossed", "Dry"))

    assert [f["type"] for f in manager.sent] == ["actuator.state_changed", "alert.created"]
    assert manager.sent[0]["payload"]["state"] == "running"
    assert manager.sent[1]["payload"]["severity"] == "warning"
    assert manager.sent[1]["payload"]["event_type"] == "threshold.crossed"


# --- ConnectionManager -------------------------------------------------------

class FakeSocket:
    def __init__(self, broken=False):
        self.broken, self.received = broken, []

    async def accept(self):
        pass

    async def send_json(self, message):
        if self.broken:
            raise RuntimeError("socket closed")
        self.received.append(message)


def test_broadcast_reaches_clients_and_drops_broken_sockets():
    async def scenario():
        manager = ConnectionManager()
        good, broken = FakeSocket(), FakeSocket(broken=True)
        await manager.connect(good)
        await manager.connect(broken)
        await manager.broadcast({"type": "ping"})
        return manager, good

    manager, good = asyncio.run(scenario())
    assert good.received == [{"type": "ping"}]
    assert manager.client_count() == 1          # the broken socket was removed


def test_broadcast_threadsafe_without_a_loop_is_a_no_op():
    ConnectionManager().broadcast_threadsafe({"type": "ping"})   # must not raise


# --- Translator source argument (Phase 5 adapter, extended) ---------------------

def test_translate_defaults_to_mqtt_and_accepts_http():
    adapter = MqttSensorAdapter(clock=lambda: NOW)
    assert adapter.translate(DEVICE, {"value": 0.3, "unit": "vwc"}).source == "mqtt"
    assert adapter.translate(DEVICE, {"value": 0.3, "unit": "vwc"}, source="http").source == "http"


def test_http_is_a_valid_reading_source_but_unknown_ones_are_not():
    Reading(device_id=DEVICE, value=0.3, unit="vwc", source="http", recorded_at=NOW)
    with pytest.raises(ValueError):
        Reading(device_id=DEVICE, value=0.3, unit="vwc", source="carrier-pigeon", recorded_at=NOW)


# --- MQTT topics and bridge (no broker: start() is never called) ------------------

def test_topics_round_trip():
    assert reading_topic(DEVICE) == f"greenhouse/devices/{DEVICE}/reading"
    assert config_topic(DEVICE) == f"greenhouse/devices/{DEVICE}/config"
    assert parse_reading_topic(reading_topic(DEVICE)) == DEVICE


@pytest.mark.parametrize(
    "topic",
    [
        "greenhouse/devices/not-a-uuid/reading",
        f"greenhouse/devices/{DEVICE}/config",
        f"other/devices/{DEVICE}/reading",
        f"greenhouse/devices/{DEVICE}/reading/extra",
    ],
)
def test_unexpected_topics_are_rejected(topic):
    assert parse_reading_topic(topic) is None


@pytest.fixture
def bridge():
    received = []
    return MqttBridge("mqtt://broker:1884", lambda device_id, payload: received.append((device_id, payload))), received


def test_bridge_hands_valid_json_to_the_handler(bridge):
    b, received = bridge
    b.handle_message(reading_topic(DEVICE), b'{"value": 0.29, "unit": "vwc"}\r\n')
    assert received == [(DEVICE, {"value": 0.29, "unit": "vwc"})]


@pytest.mark.parametrize(
    "topic, raw",
    [
        ("greenhouse/devices/nope/reading", b'{"value": 0.3, "unit": "vwc"}'),   # bad topic
        (reading_topic(DEVICE), b"not json"),                                     # not JSON
        (reading_topic(DEVICE), b"[0.3]"),                                        # not an object
    ],
)
def test_bridge_drops_bad_messages_without_raising(bridge, topic, raw):
    b, received = bridge
    b.handle_message(topic, raw)
    assert received == []


# --- Retained config only for MQTT devices with a broker ----------------------------

class RecordingBridge:
    def __init__(self):
        self.published = []

    def publish_config(self, device_id, sampling_interval_seconds, tracking_enabled):
        self.published.append((device_id, sampling_interval_seconds, tracking_enabled))


def sensor(protocol):
    return Device(
        device_type="moisture_sensor", role="sensor", device_family="edge", display_name="probe",
        default_config={"protocol": protocol}, id=DEVICE,
        sampling_interval_seconds=20, tracking_enabled=False,
    )


def test_mqtt_device_with_broker_gets_a_retained_config():
    fake = RecordingBridge()
    assert publish_sampling_config(sensor("mqtt"), fake) is True
    assert fake.published == [(DEVICE, 20, False)]


@pytest.mark.parametrize("protocol", ["http", "simulation"])
def test_non_mqtt_devices_publish_nothing(protocol):
    fake = RecordingBridge()
    assert publish_sampling_config(sensor(protocol), fake) is False
    assert fake.published == []


def test_no_broker_publishes_nothing():
    assert publish_sampling_config(sensor("mqtt"), None) is False