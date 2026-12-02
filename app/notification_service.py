import uuid
from datetime import datetime
from typing import List, Callable, Awaitable, Optional
from app.state_machine import DeskState
from app.schemas import AlertNotificationPayload

class NotificationBroadcastService:
    def __init__(self, max_history: int = 50):
        self.max_history = max_history
        self.notifications: List[dict] = []
        # Görev 8'de WebSocket yayın fonksiyonunu buraya bağlayacağız
        self._ws_broadcaster: Optional[Callable[[dict], Awaitable[None]]] = None

    def register_ws_broadcaster(self, broadcaster: Callable[[dict], Awaitable[None]]):
        """Canlı WebSocket yayın kanalını bildirim servisine bağlar."""
        self._ws_broadcaster = broadcaster

    async def publish_alert(self, desk_id: int, new_state: DeskState) -> Optional[AlertNotificationPayload]:
        """20 dk uyarı veya 30 dk otomatik boşaltma anında bildirim üretir ve yayınlar."""
        if new_state == DeskState.ALERTED_DESK:
            alert_type = "20_MIN_WARNING"
            message = f"Masa {desk_id}, 20 dakikadır boş bırakıldı. 10 dakika içinde dönülmezse boşa çıkarılacak."
        elif new_state == DeskState.VACANT_30MIN:
            alert_type = "30_MIN_AUTO_RELEASE"
            message = f"Masa {desk_id}, 30 dakika dolduğu için otomatik olarak boşa çıkarıldı."
        else:
            return None

        payload = AlertNotificationPayload(
            alert_id=f"ALT-{uuid.uuid4().hex[:8].upper()}",
            desk_id=desk_id,
            alert_type=alert_type,
            state=new_state,
            message=message,
            created_at=datetime.now()
        )

        record = payload.model_dump()
        record["acknowledged"] = False
        self.notifications.insert(0, record)  # En yeni bildirim en üstte

        # Geçmiş limitini koru
        if len(self.notifications) > self.max_history:
            self.notifications.pop()

        print(f"[Notification Broadcast] {alert_type} -> Masa {desk_id}: {message}")

        # WebSocket bağlıysa anında dashboard'a it (push)
        if self._ws_broadcaster:
            await self._ws_broadcaster({
                "event": "NEW_ALERT",
                "data": payload.model_dump(mode="json")
            })

        return payload

    def get_recent_alerts(self, only_unacknowledged: bool = False) -> List[AlertNotificationPayload]:
        """Dashboard arayüzü için bildirim listesini döner."""
        items = self.notifications
        if only_unacknowledged:
            items = [n for n in items if not n["acknowledged"]]
        return [AlertNotificationPayload(**item) for item in items]

    def acknowledge_alert(self, alert_id: str) -> bool:
        """Görevli/Dashboard bildirimi okundu olarak işaretlediğinde çağrılır."""
        for item in self.notifications:
            if item["alert_id"] == alert_id:
                item["acknowledged"] = True
                return True
        return False