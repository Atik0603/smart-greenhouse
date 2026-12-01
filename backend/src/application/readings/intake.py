import logging
from uuid import UUID

from src.application.readings.dto import ReadingDto
from src.application.readings.service import ReadingIngest
from src.infrastructure.adapters.sensors.mqtt import MqttSensorAdapter

logger = logging.getLogger(__name__)


class DeviceReadingIntake:
    """Pushed device payloads (HTTP now, MQTT in Step 6): translate, then ingest.
    It never stores or publishes anything itself."""

    def __init__(self, ingest: ReadingIngest, translator: MqttSensorAdapter | None = None) -> None:
        self._ingest = ingest
        self._translator = translator or MqttSensorAdapter()

    def accept(self, device_id: UUID, payload: dict, source: str) -> ReadingDto:
        reading = self._translator.translate(device_id, payload, source=source)   # bad payload → SensorReadError
        return self._ingest.record(device_id, reading=reading)                     # unknown device → DeviceNotFoundError