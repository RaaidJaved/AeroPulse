import asyncio
from typing import Set
from fastapi import WebSocket

SEND_TIMEOUT_SECONDS = 2.0

class WebSocketManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.discard(websocket)

    async def _send_with_timeout(self, connection: WebSocket, message: str):
        await asyncio.wait_for(connection.send_text(message), timeout=SEND_TIMEOUT_SECONDS)

    async def broadcast(self, message: str) -> int:
        if not self.active_connections:
            return 0

        connections = list(self.active_connections)
        results = await asyncio.gather(
            *(self._send_with_timeout(conn, message) for conn in connections),
            return_exceptions=True,
        )

        sent = 0
        for conn, result in zip(connections, results):
            if isinstance(result, Exception):
                self.disconnect(conn)
            else:
                sent += 1
        return sent

ws_manager = WebSocketManager()
