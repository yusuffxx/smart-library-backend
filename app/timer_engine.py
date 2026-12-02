import asyncio
from datetime import datetime
from typing import Dict, Optional
from app.state_machine import LibraryStateManager, DeskState
from app.database import log_state_transition
from app.notification_service import NotificationBroadcastService

class AsyncDeskTimerEngine:
    def __init__(
        self,
        state_manager: LibraryStateManager,
        notification_service: Optional[NotificationBroadcastService] = None,
        warning_seconds: int = 1200,
        release_seconds: int = 1800
    ):
        """
        Varsayılan süreler:
        - warning_seconds = 1200 sn (20 dakika -> ALERTED_DESK)
        - release_seconds = 1800 sn (30 dakika -> VACANT_30MIN)
        """
        self.state_manager = state_manager
        self.notification_service = notification_service
        self.warning_seconds = warning_seconds
        self.release_seconds = release_seconds
        self.active_timers: Dict[int, asyncio.Task] = {}

    def start_timer(self, desk_id: int):
        """Öğrenci masadan ayrıldığında ilgili masa için arka plan sayacını başlatır."""
        self.cancel_timer(desk_id)
        task = asyncio.create_task(self._run_desk_countdown(desk_id))
        self.active_timers[desk_id] = task
        print(f"[Timer - Masa {desk_id}] Arka plan sayacı başlatıldı.")

    def cancel_timer(self, desk_id: int):
        """Öğrenci masaya geri döndüğünde sayacı iptal eder."""
        task = self.active_timers.pop(desk_id, None)
        if task and not task.done():
            task.cancel()
            print(f"[Timer - Masa {desk_id}] Öğrenci döndüğü için sayaç iptal edildi.")

    async def _run_desk_countdown(self, desk_id: int):
        """20. dakikada uyarıyı, 30. dakikada otomatik boşaltmayı tetikleyen asenkron döngü."""
        try:
            desk = self.state_manager.desks[desk_id]
            away_started_iso = desk.away_since.isoformat() if desk.away_since else datetime.now().isoformat()

            # 1. Aşama: 20 dakika (warning_seconds) bekle
            await asyncio.sleep(self.warning_seconds)
            if desk.state == DeskState.AWAY_20MIN:
                old_state = desk.state.value
                desk.transition_to(DeskState.ALERTED_DESK, "20 dakika doldu (Asenkron Zamanlayıcı)")
                log_state_transition(
                    desk_id=desk_id,
                    old_state=old_state,
                    new_state=DeskState.ALERTED_DESK.value,
                    reason="20 dakika doldu - Uyarı tetiklendi",
                    away_since=away_started_iso
                )
                # Dashboard bildirim servisini tetikle
                if self.notification_service:
                    await self.notification_service.publish_alert(desk_id, DeskState.ALERTED_DESK)

            # 2. Aşama: Kalan 10 dakikayı (toplam 30 dk) bekle
            remaining_to_release = max(0, self.release_seconds - self.warning_seconds)
            await asyncio.sleep(remaining_to_release)
            if desk.state == DeskState.ALERTED_DESK:
                old_state = desk.state.value
                desk.transition_to(DeskState.VACANT_30MIN, "30 dakika doldu (Asenkron Zamanlayıcı)")
                log_state_transition(
                    desk_id=desk_id,
                    old_state=old_state,
                    new_state=DeskState.VACANT_30MIN.value,
                    reason="30 dakika doldu - Masa otomatik boşaltıldı",
                    away_since=away_started_iso
                )
                # Dashboard bildirim servisini tetikle
                if self.notification_service:
                    await self.notification_service.publish_alert(desk_id, DeskState.VACANT_30MIN)
                self.active_timers.pop(desk_id, None)

        except asyncio.CancelledError:
            pass

    def get_remaining_seconds(self, desk_id: int) -> Optional[int]:
        """Masa boş bırakıldıysa 30 dakikalık (release_seconds) sınıra kaç saniye kaldığını hesaplar."""
        desk = self.state_manager.desks.get(desk_id)
        if not desk or not desk.away_since:
            return None
        if desk.state not in (DeskState.AWAY_20MIN, DeskState.ALERTED_DESK):
            return None

        elapsed = (datetime.now() - desk.away_since).total_seconds()
        remaining = int(max(0, self.release_seconds - elapsed))
        return remaining
    