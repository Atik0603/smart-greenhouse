from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from src.application.events.composition import get_connection_manager

router = APIRouter()


@router.websocket("/api/ws")
async def dashboard_socket(websocket: WebSocket) -> None:
    """Dashboard live updates. Browsers only: devices use HTTP or MQTT, never this socket."""
    manager = get_connection_manager()
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()   # nothing is expected; this just waits until the browser leaves
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)