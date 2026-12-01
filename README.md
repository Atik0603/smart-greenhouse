# smart-greenhouse

A smart greenhouse dashboard built step by step for an OOP and design patterns course.
Sensors report soil moisture, light and temperature; zones have moisture thresholds; pumps and
lights are driven through commands; alerts and readings reach the dashboard live over a WebSocket.

| Layer    | Stack                                                         |
| -------- | ------------------------------------------------------------- |
| Backend  | Python 3.11, FastAPI, SQLAlchemy 2, Alembic, paho-mqtt         |
| Database | PostgreSQL 16                                                 |
| Frontend | React, TypeScript, Vite, Tailwind CSS                         |
| Runtime  | Docker Compose (optional Mosquitto broker behind a profile)   |

## Design patterns

Each pattern has its own write-up in [`docs/patterns`](docs/patterns), and each phase's report
answers are in [`docs/phases`](docs/phases).

| Phase | Pattern          | Where it lives in the app                                              |
| ----- | ---------------- | ---------------------------------------------------------------------- |
| 2     | Factory Method   | Sensor creators (moisture, light, temperature)                         |
| 3     | Abstract Factory | Device families (simulation, edge) provisioned as matching kits         |
| 4     | Builder          | Location configuration with zones and thresholds                       |
| 5     | Adapter          | Simulation, MQTT-style and vendor sensors behind one `SensorPort`       |
| 6     | Strategy         | Automation strategies (conservative, aggressive)                       |
| 7     | Facade           | `LocationOverviewFacade` for the overview panel                        |
| 8     | State            | Actuator lifecycle (off, idle, running, maintenance, error)            |
| 9     | Decorator        | Logging and max-run-time wrappers around actuator adapters             |
| 10    | Command          | `start_pump`, `stop_pump`, `set_light_level` with a command log        |
| 11    | Observer         | Event bus, alert persistence, event feed                               |
| 12    | (production)     | Live WebSocket, device HTTP, optional MQTT, schema hardening, seed     |

## Quick start (Docker)

Prerequisite: Docker Desktop.

```powershell
Copy-Item .env.example .env
docker compose up -d --build
docker compose exec backend alembic upgrade head
```

| What                 | URL                                  |
| -------------------- | ------------------------------------ |
| Dashboard            | http://localhost:5174                |
| API reference        | http://localhost:8001/scalar         |
| Health               | http://localhost:8001/health         |
| Live events          | ws://localhost:8001/api/ws           |

The migrations end with an idempotent demo seed: a **Demo Greenhouse** with **Bench 1**
(moisture 0.20–0.45) and **Bench 2** (0.30–0.60), a tracked simulation moisture sensor sampling
every 5 s and a water pump in Bench 1. The seed uses fixed ids with `ON CONFLICT DO NOTHING`,
so running the migrations again never duplicates it. The dashboard shows live data within seconds
of starting.

## API

- **REST** lives under `/api` (`/health` stays at the root for container checks). Scalar at
  `/scalar` lists every route with its schemas.
- **WebSocket** `GET /api/ws`: the dashboard's single live connection. The server only sends;
  each frame is JSON `{ "type": ..., "payload": ... }`:

  | `type`                   | Sent when                                          |
  | ------------------------ | -------------------------------------------------- |
  | `reading.created`        | a reading is stored for a sensor with tracking on  |
  | `actuator.state_changed` | an actuator moves to a new lifecycle state         |
  | `alert.created`          | an alert row is stored                             |

  The WebSocket is one more subscriber on the same event bus as the alerts (Phase 11), so routes
  never send frames themselves. While the socket is down, the dashboard shows
  **Offline · polling** and falls back to polling until it reconnects.

### Device HTTP

A real controller (for example an ESP32) uses two routes. Every reading goes through the Phase 5
translator and then `ReadingIngest`, the single writer, which publishes only when tracking is on.

| Route                                     | Purpose                                                        |
| ----------------------------------------- | -------------------------------------------------------------- |
| `GET  /api/devices/{device_id}/sampling`  | `{ sampling_interval_seconds, tracking_enabled }` to follow    |
| `POST /api/devices/{device_id}/readings`  | `{ value, unit, recorded_at? }` → stored with `source: http`   |

An unknown device is logged and dropped (404). An invalid payload is rejected (422 or 400).

Smoke test (PowerShell), with the id of any sensor from `GET /api/devices`:

```powershell
$id = "PASTE-A-SENSOR-ID"
Invoke-RestMethod "http://localhost:8001/api/devices/$id/sampling"
Invoke-RestMethod "http://localhost:8001/api/devices/$id/readings" -Method Post -ContentType "application/json" -Body '{"value": 0.33, "unit": "vwc"}'
```

## Optional MQTT

The app runs fully **without** a broker; that is the default. To try MQTT:

1. Add `MQTT_BROKER_URL=mqtt://mosquitto:1883` to `.env`.
2. Start the broker profile: `docker compose --profile mqtt up -d`.

The backend then subscribes to `greenhouse/devices/+/reading` and sends each message through the
same translator and ingest as device HTTP, with `source: mqtt`. When the sampling settings of a
device with `protocol: mqtt` are changed, the backend publishes a **retained** config to
`greenhouse/devices/{device_id}/config`, so a controller that connects later still receives it.

```powershell
'{"value": 0.29, "unit": "vwc"}' | docker compose exec -T mosquitto mosquitto_pub -t "greenhouse/devices/$id/reading" -s
docker compose exec -T mosquitto mosquitto_sub -t "greenhouse/devices/$id/config" -C 1 -v -W 5
```

To go back to running without a broker, remove or comment out `MQTT_BROKER_URL` in `.env`, then
run `docker compose --profile mqtt stop mosquitto` and `docker compose up -d backend`.

## Tests

Integration tests run against a separate `*_test` database and refuse to touch any other database.

```powershell
$devDb  = docker compose exec backend printenv DATABASE_URL
$testDb = $devDb.Trim() + "_test"
docker compose exec db psql -U greenhouse -d greenhouse -c "CREATE DATABASE greenhouse_test;"   # once
docker compose exec -e DATABASE_URL=$testDb backend alembic upgrade head
docker compose exec -e TEST_DATABASE_URL=$testDb backend pytest
```

Without `TEST_DATABASE_URL`, only the unit tests run, and the integration tests are skipped.

## Project layout

```text
backend/
  src/
    domain/          entities, rules, events, ports (no framework imports)
    application/     services, DTOs, event bus wiring, realtime subscriber
    infrastructure/  database, repositories, sensor/actuator adapters, MQTT bridge
    interfaces/      FastAPI routes, WebSocket, sampler and MQTT runners
  alembic/           migrations (the last one adds indexes and the demo seed)
  tests/
frontend/src/
  services/          REST client, realtime socket, connection status hook
  features/          sensors, actuators, automation, overview
  components/        layout, health and connection badges, shared UI
  pages/             dashboard page
mosquitto/           broker config for the optional mqtt profile
docs/                pattern write-ups and phase report answers
```