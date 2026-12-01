import json
import logging
from typing import Callable
from urllib.parse import urlparse
from uuid import UUID

import paho.mqtt.client as mqtt

from src.infrastructure.mqtt.topics import READING_TOPIC_FILTER, config_topic, parse_reading_topic

logger = logging.getLogger(__name__)

ReadingHandler = Callable[[UUID, dict], None]


class MqttBridge:
    """The only class that talks to the broker. Transport only: it knows topics and JSON,
    and hands each reading to `on_reading`. It never validates, stores or publishes events."""

    def __init__(self, broker_url: str, on_reading: ReadingHandler) -> None:
        url = urlparse(broker_url)
        self._host = url.hostname or "localhost"
        self._port = url.port or 1883
        self._on_reading = on_reading
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="greenhouse-backend")
        self._client.reconnect_delay_set(min_delay=1, max_delay=10)
        self._client.on_connect = self._handle_connect
        self._client.on_message = self._handle_message

    # --- lifecycle -------------------------------------------------------
    def start(self) -> None:
        # connect_async + loop_start: never blocks startup, and keeps retrying if the
        # broker is not up yet. Callbacks run on paho's own background thread.
        self._client.connect_async(self._host, self._port, keepalive=30)
        self._client.loop_start()
        logger.info("MQTT bridge started for %s:%s", self._host, self._port)

    def stop(self) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    # --- outbound: retained config for a controller ------------------------
    def publish_config(self, device_id: UUID, sampling_interval_seconds: int, tracking_enabled: bool) -> None:
        payload = json.dumps(
            {"sampling_interval_seconds": sampling_interval_seconds, "tracking_enabled": tracking_enabled}
        )
        # retain=True: the broker keeps the last config, so a device that connects later still gets it
        self._client.publish(config_topic(device_id), payload, qos=1, retain=True)

    # --- inbound: paho callbacks (background thread) -------------------------
    def _handle_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            logger.warning("MQTT connect failed: %s", reason_code)
            return
        # Subscribing here (not in start) re-subscribes after every reconnect.
        client.subscribe(READING_TOPIC_FILTER, qos=1)
        logger.info("MQTT connected, subscribed to %s", READING_TOPIC_FILTER)

    def _handle_message(self, client, userdata, msg) -> None:
        # paho does not swallow callback errors, and one would stop its thread,
        # so every bad message is logged and dropped here.
        try:
            self.handle_message(msg.topic, msg.payload)
        except Exception:
            logger.exception("MQTT message on %s failed", msg.topic)

    def handle_message(self, topic: str, raw: bytes) -> None:
        device_id = parse_reading_topic(topic)
        if device_id is None:
            logger.warning("Dropped MQTT message on unexpected topic %s", topic)
            return
        try:
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("Dropped MQTT reading for %s: payload is not JSON", device_id)
            return
        if not isinstance(payload, dict):
            logger.warning("Dropped MQTT reading for %s: payload is not a JSON object", device_id)
            return
        self._on_reading(device_id, payload)