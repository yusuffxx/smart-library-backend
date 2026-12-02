import asyncio
from typing import Dict
from app.state_machine import LibraryStateManager, DeskState
from app.timer_engine import AsyncDeskTimerEngine
from app.database import log_state_transition

class VisionDebounceFilter:
    def __init__(
        self,
        state_manager: LibraryStateManager,
        timer_engine: AsyncDeskTimerEngine,
        grace_window_seconds: float = 15.0
    ):
        """
        Varsayılan tolerans süresi: 15.0 saniye.
        Anlık kamera algılama kopmalarının (false-drop) yanlışlıkla sayaç başlatmasını önler.
        """
        self.state_manager = state_manager
        self.timer_engine = timer_engine
        self.grace_window_seconds = grace_window_seconds
        self.pending_drops: Dict[int, asyncio.Task] = {}

    def process_vision_signal(self, desk_id: int, person_detected: bool):
        """Görüntü işlemeden gelen ham sinyali 15 saniyelik tolerans filtresinden geçirir."""
        desk = self.state_manager.desks.get(desk_id)
        if not desk:
            return

        if person_detected:
            # 1. Eğer 15 sn'lik tolerans beklemesi varsa, anlık kopma (glitch) demektir -> İptal et!
            pending_task = self.pending_drops.pop(desk_id, None)
            if pending_task and not pending_task.done():
                pending_task.cancel()
                print(f"[Debounce - Masa {desk_id}] Anlık kopma (glitch) filtrelendi! Masa kesintisiz OCCUPIED kaldı.")
                return

            # 2. Masa gerçekten boş veya uyarı durumundaysa öğrenci oturmuş/geri dönmüştür
            if desk.state != DeskState.OCCUPIED:
                old_state = desk.state.value
                self.state_manager.handle_vision_event(desk_id, True)
                self.timer_engine.cancel_timer(desk_id)
                log_state_transition(
                    desk_id=desk_id,
                    old_state=old_state,
                    new_state=DeskState.OCCUPIED.value,
                    reason="Kişi algılandı (Oturdu / Geri döndü)"
                )
        else:
            # Kişi algılanmadı: Masa OCCUPIED ise hemen AWAY_20MIN yapma, 15 sn bekle
            if desk.state == DeskState.OCCUPIED and desk_id not in self.pending_drops:
                print(f"[Debounce - Masa {desk_id}] Kişi kayboldu, {self.grace_window_seconds} sn tolerans penceresi başladı...")
                task = asyncio.create_task(self._confirm_absence(desk_id))
                self.pending_drops[desk_id] = task

    async def _confirm_absence(self, desk_id: int):
        """15 saniye boyunca kişi geri dönmezse ayrılışı kesinleştirir."""
        try:
            await asyncio.sleep(self.grace_window_seconds)
            self.pending_drops.pop(desk_id, None)

            desk = self.state_manager.desks[desk_id]
            if desk.state == DeskState.OCCUPIED:
                old_state = desk.state.value
                self.state_manager.handle_vision_event(desk_id, False)
                away_iso = desk.away_since.isoformat() if desk.away_since else None
                log_state_transition(
                    desk_id=desk_id,
                    old_state=old_state,
                    new_state=DeskState.AWAY_20MIN.value,
                    reason=f"{self.grace_window_seconds} sn tolerans doldu - Ayrılış onaylandı",
                    away_since=away_iso
                )
                self.timer_engine.start_timer(desk_id)
        except asyncio.CancelledError:
            pass