from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from app.state_machine import DeskState

# 1. Computer Vision -> Backend Veri Sözleşmesi
class VisionEventPayload(BaseModel):
    desk_id: int = Field(..., ge=1, le=5, description="Masa numarası (1 ile 5 arası)")
    person_detected: bool = Field(..., description="Masada kişi algılandı mı?")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="CV modelinin güven skoru (0.0 - 1.0)")
    timestamp: datetime = Field(default_factory=datetime.now, description="Olayın algılandığı zaman damgası")

# 2. Backend -> Frontend Tekil Masa Durumu Sözleşmesi
class DeskStatusResponse(BaseModel):
    desk_id: int
    state: DeskState
    last_state_change: datetime
    away_since: Optional[datetime] = None
    remaining_seconds: Optional[int] = Field(
        default=None, 
        description="Masa boş bırakıldıysa 30 dakikalık (1800 sn) otomatik boşaltmaya kalan süre"
    )

# 3. Backend -> Frontend Canlı Uyarı Bildirimi Sözleşmesi
class AlertNotificationPayload(BaseModel):
    alert_id: str
    desk_id: int
    alert_type: str = Field(..., description="Örn: '20_MIN_WARNING' veya '30_MIN_AUTO_RELEASE'")
    state: DeskState
    message: str
    created_at: datetime = Field(default_factory=datetime.now)

# 4. Backend -> Frontend Genel İstatistik Sözleşmesi
class LibraryStatsResponse(BaseModel):
    total_desks: int = 5
    occupied_count: int
    vacant_count: int
    away_count: int
    alerted_count: int
    desks: List[DeskStatusResponse]