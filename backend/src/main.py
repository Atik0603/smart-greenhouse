from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from scalar_fastapi import get_scalar_api_reference

from src.infrastructure.settings import settings
from src.interfaces.api.health import router as health_router

from src.interfaces.api.sensors import router as sensors_router

from src.interfaces.api.devices import router as devices_router

from src.interfaces.api.locations import router as locations_router

import asyncio
from contextlib import asynccontextmanager

from src.interfaces.sampler_runner import sampler_enabled, sampler_loop

from src.interfaces.api.automation import router as automation_router

from src.interfaces.api.overview import router as overview_router
from src.interfaces.api.actuators import router as actuators_router
from src.interfaces.api.commands import router as commands_router
from src.interfaces.api.alerts import router as alerts_router

from src.application.events.composition import get_connection_manager, get_event_bus
from src.interfaces.api.ws import router as ws_router
from src.interfaces.mqtt_runner import get_mqtt_bridge

import logging

# Uvicorn only sets up its own loggers. Give our "src.*" loggers a handler, at INFO.
# Only the "src" logger, not the root: setting the root to INFO would also turn on SQLAlchemy's SQL logging.
_app_logger = logging.getLogger("src")
if not _app_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s - %(message)s"))
    _app_logger.addHandler(_handler)
    _app_logger.setLevel(logging.INFO)
    _app_logger.propagate = False

@asynccontextmanager
async def lifespan(app: FastAPI):
    get_connection_manager().attach_loop(asyncio.get_running_loop())
    get_event_bus()
    task = asyncio.create_task(sampler_loop()) if sampler_enabled() else None
    bridge = get_mqtt_bridge()
    if bridge is not None:
        bridge.start()          # after attach_loop, so MQTT readings can reach the socket
    yield
    if bridge is not None:
        bridge.stop()
    if task is not None:
        task.cancel()

app = FastAPI(lifespan=lifespan, title="Smart Greenhouse API", docs_url=None)  # disable built-in Swagger /docs

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(sensors_router)
app.include_router(devices_router)
app.include_router(locations_router)
app.include_router(automation_router)
app.include_router(overview_router)
app.include_router(actuators_router)
app.include_router(commands_router)
app.include_router(alerts_router)
app.include_router(ws_router)

@app.get("/scalar", include_in_schema=False)
def scalar_docs():
    return get_scalar_api_reference(openapi_url="/openapi.json", title=app.title)