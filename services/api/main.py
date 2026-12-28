import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from services.common.logging import setup_logger
from services.api.websocket_manager import ws_manager
from services.api.redis_subscriber import start_redis_listener
from services.api.routers import flights

logger = setup_logger("api-main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting AeroPulse FastAPI Gateway...")
    listener_task = asyncio.create_task(start_redis_listener())
    yield
    logger.info("Shutting down AeroPulse Gateway...")
    listener_task.cancel()
    try:
        await listener_task
    except asyncio.CancelledError:
        pass

app = FastAPI(
    title="AeroPulse • Live Radar API",
    description="Sub-second airspace telemetry and runway meteorology stream gateway.",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(flights.router)

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "aeropulse-api",
        "ws_clients": len(ws_manager.active_connections),
    }

@app.websocket("/ws/live")
async def websocket_live_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    logger.info("Client connected to live flight WebSocket", client=str(websocket.client), total=len(ws_manager.active_connections))
    try:
        while True:
            text = await websocket.receive_text()
            if text == "ping":
                await websocket.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
        logger.info("Client disconnected from WebSocket", total=len(ws_manager.active_connections))
    except Exception:
        ws_manager.disconnect(websocket)
