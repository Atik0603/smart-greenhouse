import logging
from functools import lru_cache
from uuid import UUID

from src.application.events.composition import get_event_bus
from src.application.readings.intake import DeviceReadingIntake
from src.application.readings.service import ReadingIngest
from src.domain.devices.entity import Device
from src.domain.devices.errors import DeviceNotFoundError
from src.domain.sensors.ports import SensorReadError
from src.infrastructure.adapters.sensors.selector import select_sensor_adapter
from src.infrastructure.db import SessionLocal
from src.infrastructure.mqtt.bridge import MqttBridge
from src.infrastructure.persistence.device_repository import DeviceRepository
from src.infrastructure.persistence.reading_repository import ReadingRepository
from src.infrastructure.settings import settings

logger = logging.getLogger(__name__)


def handle_mqtt_reading(device_id: UUID, payload: dict) -> None:
    """One MQTT reading with its own session: the same intake as device HTTP, source='mqtt'."""
    db = SessionLocal()
    try:
        ingest = ReadingIngest(
            DeviceRepository(db), ReadingRepository(db), select_sensor_adapter, get_event_bus()
        )
        DeviceReadingIntake(ingest).accept(device_id, payload, source="mqtt")
    except DeviceNotFoundError:
        logger.warning("Dropped MQTT reading for unknown device %s", device_id)
    except SensorReadError as exc:
        logger.warning("Dropped MQTT reading for %s: %s", device_id, exc)
    finally:
        db.close()


@lru_cache(maxsize=1)
def get_mqtt_bridge() -> MqttBridge | None:
    """None when MQTT_BROKER_URL is not set: the app runs exactly as before, no broker needed."""
    if not settings.mqtt_broker_url:
        return None
    return MqttBridge(settings.mqtt_broker_url, handle_mqtt_reading)


def publish_sampling_config(device: Device, bridge: MqttBridge | None) -> bool:
    """After a sampling PATCH: push the retained config, but only for MQTT devices with a broker."""
    if bridge is None or device.default_config.get("protocol") != "mqtt":
        return False
    bridge.publish_config(device.id, device.sampling_interval_seconds, device.tracking_enabled)
    return True