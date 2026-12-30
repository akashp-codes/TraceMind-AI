from fastapi import WebSocket
from typing import Dict, List


class ConnectionManager:

    def __init__(self):
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, application_id: int):
        await websocket.accept()

        if application_id not in self.active_connections:
            self.active_connections[application_id] = []

        self.active_connections[application_id].append(websocket)

    def disconnect(self, websocket: WebSocket, application_id: int):
        if application_id in self.active_connections:
            if websocket in self.active_connections[application_id]:
                self.active_connections[application_id].remove(websocket)

            if not self.active_connections[application_id]:
                del self.active_connections[application_id]

    async def broadcast(self, application_id: int, message: dict):
        connections = self.active_connections.get(application_id, [])

        for connection in connections.copy():
            try:
                await connection.send_json(message)
            except Exception:
                self.disconnect(connection, application_id)


manager = ConnectionManager()