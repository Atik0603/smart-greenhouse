"""Phase 12 integration tests: device HTTP routes and the live WebSocket."""
import logging
import os
import time

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="Integration tests need TEST_DATABASE_URL pointing at a *_test database",
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from src.application.events.composition import get_connection_manager  # noqa: E402
from src.infrastructure.db import engine  # noqa: E402
from src.main import app  # noqa: E402

MISSING_ID = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def client():
    assert engine.url.database.endswith("_test"), "Refusing to wipe a non-test database"
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE alerts, command_log, actuator_execution_log, actuator_states, "
                "automation_rules, sensor_readings, devices, zones, locations CASCADE"
            )
        )
    with TestClient(app) as c:
        yield c


def edge_kit(client):
    res = client.post("/api/devices/provision", params={"family": "edge"})
    assert res.status_code == 201, res.text
    devices = res.json()
    sensor = next(d for d in devices if d["device_type"] == "moisture_sensor")
    actuator = next(d for d in devices if d["role"] == "actuator")
    return sensor, actuator


def set_sampling(client, device_id, seconds, tracking):
    res = client.patch(
        f"/api/devices/{device_id}/sampling",
        json={"sampling_interval_seconds": seconds, "tracking_enabled": tracking},
    )
    assert res.status_code == 200, res.text


def post_reading(client, device_id, body):
    return client.post(f"/api/devices/{device_id}/readings", json=body)


def row_count(device_id) -> int:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT count(*) FROM sensor_readings WHERE device_id = :id"), {"id": device_id}
        ).scalar_one()


def wait_for_clients(n, timeout=2.0):
    deadline = time.monotonic() + timeout
    while get_connection_manager().client_count() < n:
        assert time.monotonic() < deadline, "WebSocket client never registered"
        time.sleep(0.01)


# --- GET sampling -----------------------------------------------------------

def test_get_sampling_returns_exactly_what_the_controller_needs(client):
    sensor, _ = edge_kit(client)
    set_sampling(client, sensor["id"], 30, False)

    res = client.get(f"/api/devices/{sensor['id']}/sampling")
    assert res.status_code == 200
    assert res.json() == {"sampling_interval_seconds": 30, "tracking_enabled": False}


def test_get_sampling_for_missing_device_is_404(client):
    assert client.get(f"/api/devices/{MISSING_ID}/sampling").status_code == 404


# --- POST readings ----------------------------------------------------------

def test_post_reading_is_translated_and_stored_with_source_http(client):
    sensor, _ = edge_kit(client)

    res = post_reading(client, sensor["id"], {"value": 0.33, "unit": "vwc"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["source"] == "http"
    assert body["value"] == 0.33
    assert row_count(sensor["id"]) == 1

    latest = client.get(f"/api/sensors/{sensor['id']}/readings", params={"limit": 1}).json()
    assert latest[0]["source"] == "http"


def test_post_reading_keeps_a_device_timestamp(client):
    sensor, _ = edge_kit(client)
    res = post_reading(
        client, sensor["id"], {"value": 0.3, "unit": "vwc", "recorded_at": "2026-12-01T10:00:00+00:00"}
    )
    assert res.status_code == 201, res.text
    assert res.json()["recorded_at"].startswith("2026-12-01T10:00:00")


def test_unknown_device_is_logged_and_dropped(client, caplog, monkeypatch):
    # main.py stops "src" logs propagating to the root (to avoid duplicates); caplog listens on the root.
    monkeypatch.setattr(logging.getLogger("src"), "propagate", True)
    res = post_reading(client, MISSING_ID, {"value": 0.3, "unit": "vwc"})
    assert res.status_code == 404
    assert "Dropped HTTP reading for unknown device" in caplog.text


@pytest.mark.parametrize(
    "body, expected",
    [
        ({"value": "wet", "unit": "vwc"}, 422),                                   # Pydantic: not a number
        ({"value": 0.3}, 422),                                                    # Pydantic: unit missing
        ({"value": 0.3, "unit": "  "}, 400),                                      # translator: empty unit
        ({"value": 0.3, "unit": "vwc", "recorded_at": "2026-12-01T10:00:00"}, 400),  # translator: no timezone
    ],
)
def test_invalid_payloads_are_rejected_and_not_stored(client, body, expected):
    sensor, _ = edge_kit(client)
    assert post_reading(client, sensor["id"], body).status_code == expected
    assert row_count(sensor["id"]) == 0


def test_posting_to_an_actuator_is_400(client):
    _, actuator = edge_kit(client)
    assert post_reading(client, actuator["id"], {"value": 0.3, "unit": "vwc"}).status_code == 400


# --- WebSocket ---------------------------------------------------------------

def test_http_reading_is_pushed_to_the_dashboard_socket(client):
    sensor, _ = edge_kit(client)

    with client.websocket_connect("/api/ws") as ws:
        wait_for_clients(1)
        post_reading(client, sensor["id"], {"value": 0.41, "unit": "vwc"})
        frame = ws.receive_json()

    assert frame["type"] == "reading.created"
    assert frame["payload"]["device_id"] == sensor["id"]
    assert frame["payload"]["source"] == "http"
    assert frame["payload"]["value"] == 0.41


def test_tracking_off_stores_the_row_but_sends_no_frame(client):
    sensor, _ = edge_kit(client)

    with client.websocket_connect("/api/ws") as ws:
        wait_for_clients(1)
        set_sampling(client, sensor["id"], 60, False)
        post_reading(client, sensor["id"], {"value": 0.11, "unit": "vwc"})   # stored, not published
        set_sampling(client, sensor["id"], 60, True)
        post_reading(client, sensor["id"], {"value": 0.22, "unit": "vwc"})   # stored and published
        frame = ws.receive_json()

    # The first frame to arrive is the tracked one: the untracked reading never reached the socket.
    assert frame["type"] == "reading.created"
    assert frame["payload"]["value"] == 0.22
    assert row_count(sensor["id"]) == 2