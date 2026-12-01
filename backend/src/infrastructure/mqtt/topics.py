from uuid import UUID

PREFIX = "greenhouse/devices"
READING_TOPIC_FILTER = f"{PREFIX}/+/reading"   # '+' matches exactly one level: the device id


def reading_topic(device_id: UUID) -> str:
    return f"{PREFIX}/{device_id}/reading"


def config_topic(device_id: UUID) -> str:
    return f"{PREFIX}/{device_id}/config"


def parse_reading_topic(topic: str) -> UUID | None:
    """'greenhouse/devices/<uuid>/reading' -> UUID; anything else -> None."""
    parts = topic.split("/")
    if len(parts) != 4 or f"{parts[0]}/{parts[1]}" != PREFIX or parts[3] != "reading":
        return None
    try:
        return UUID(parts[2])
    except ValueError:
        return None