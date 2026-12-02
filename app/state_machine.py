from enum import Enum
from datetime import datetime
from typing import Dict, Optional

class DeskState(str, Enum):
    VACANT = "VACANT"               # Masa tamamen boş
    OCCUPIED = "OCCUPIED"           # Masa dolu (Öğrenci masada)
    AWAY_20MIN = "AWAY_20MIN"       # Öğrenci kalktı, 20 dk sayacı çalışıyor
    ALERTED_DESK = "ALERTED_DESK"   # 20 dk doldu, uyarı verildi (30 dk'ya gidiyor)
    VACANT_30MIN = "VACANT_30MIN"   # 30 dk doldu, ihlal/otomatik boşaltma

class Desk:
    def __init__(self, desk_id: int):
        if not 1 <= desk_id <= 5:
            raise ValueError("Sistem 5 masa ölçeğinde çalışmaktadır (ID: 1-5).")
        self.desk_id = desk_id
        self.state = DeskState.VACANT
        self.last_state_change = datetime.now()
        self.away_since: Optional[datetime] = None

    def transition_to(self, new_state: DeskState, reason: str = ""):
        old_state = self.state
        if old_state == new_state:
            return
        
        self.state = new_state
        self.last_state_change = datetime.now()
        
        if new_state == DeskState.AWAY_20MIN:
            self.away_since = datetime.now()
        elif new_state in (DeskState.OCCUPIED, DeskState.VACANT, DeskState.VACANT_30MIN):
            self.away_since = None

        print(f"[Masa {self.desk_id}] {old_state.value} -> {new_state.value} | Sebep: {reason}")

class LibraryStateManager:
    def __init__(self, total_desks: int = 5):
        self.desks: Dict[int, Desk] = {i: Desk(i) for i in range(1, total_desks + 1)}

    def handle_vision_event(self, desk_id: int, person_detected: bool):
        """Görüntü işleme (CV) modülünden gelen veriye göre durum geçişini yönetir."""
        desk = self.desks.get(desk_id)
        if not desk:
            return

        if person_detected:
            # Öğrenci masaya oturdu veya 30 dk dolmadan geri döndü
            if desk.state != DeskState.OCCUPIED:
                desk.transition_to(DeskState.OCCUPIED, "Kişi algılandı (Oturdu / Geri döndü)")
        else:
            # Kişi masadan kalktıysa ve masa daha önce doluysa sayacı başlat
            if desk.state == DeskState.OCCUPIED:
                desk.transition_to(DeskState.AWAY_20MIN, "Kişi ayrıldı, 20 dk bekleme başladı")

    def handle_timer_event(self, desk_id: int, elapsed_minutes: int):
        """Zamanlayıcı motorundan gelen süre bilgisine göre durum geçişini yönetir."""
        desk = self.desks.get(desk_id)
        if not desk:
            return

        if desk.state == DeskState.AWAY_20MIN and elapsed_minutes >= 20:
            desk.transition_to(DeskState.ALERTED_DESK, "20 dakika doldu - Uyarı tetiklendi")
        elif desk.state == DeskState.ALERTED_DESK and elapsed_minutes >= 30:
            desk.transition_to(DeskState.VACANT_30MIN, "30 dakika doldu - Masa otomatik boşaltıldı")