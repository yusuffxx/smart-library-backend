from typing import List
from fastapi import WebSocket

class WebSocketConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        """Yeni bağlanan dashboard istemcisini kabul eder ve listeye ekler."""
        await websocket.accept()
        self.active_connections.append(websocket)
        print(f"[WebSocket] Yeni dashboard bağlandı. Aktif bağlantı: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        """Bağlantısı kopan dashboard istemcisini listeden çıkarır."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            print(f"[WebSocket] Dashboard ayrıldı. Aktif bağlantı: {len(self.active_connections)}")

    async def broadcast_json(self, message: dict):
        """Bağlı olan tüm dashboard ekranlarına anlık JSON mesajı gönderir."""
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)

        for conn in disconnected:
            self.disconnect(conn)