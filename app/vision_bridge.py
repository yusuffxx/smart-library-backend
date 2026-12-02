from typing import List, Dict, Tuple, Any, Optional
from pydantic import BaseModel, Field

# --- DİLARA'NIN VISION MODÜLÜNE %100 UYUMLU VERİ SÖZLEŞMESİ ---

class VisionDetectionItem(BaseModel):
    category: str = Field(..., description="'person' veya 'item'")
    label: str = Field(..., description="Nesne etiketi (person, backpack, laptop vb.)")
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox: List[int] = Field(..., description="[x1, y1, x2, y2] piksel koordinatları")
    bbox_norm: List[float] = Field(..., description="[x1, y1, x2, y2] 0..1 normalize koordinatlar")
    anchor: List[int] = Field(..., description="[x, y] piksel anchor noktası")
    anchor_norm: List[float] = Field(..., description="[x, y] 0..1 normalize anchor noktası")
    track_id: int
    frames_seen: int = 1

class VisionFramePayload(BaseModel):
    timestamp: str
    frame_index: int
    video_time_sec: Optional[float] = 0.0
    image_size: Dict[str, int]
    inference_ms: Optional[float] = 0.0
    summary: Dict[str, Any]
    detections: List[VisionDetectionItem] = Field(default_factory=list)


# --- POLİGON EŞLEŞTİRME & MASA DURUM ÇEVİRİCİ ---

class VisionPipelineBridge:
    def __init__(self):
        # 5 masa için varsayılan 0..1 normalize poligon alanları (Frontend/Config ile güncellenebilir)
        # Her masa [x, y] köşe koordinatlarından oluşan bir çokgendir
        self.desk_polygons: Dict[int, List[Tuple[float, float]]] = {
            1: [(0.02, 0.15), (0.20, 0.15), (0.20, 0.55), (0.02, 0.55)],
            2: [(0.21, 0.15), (0.39, 0.15), (0.39, 0.55), (0.21, 0.55)],
            3: [(0.40, 0.15), (0.58, 0.15), (0.58, 0.55), (0.40, 0.55)],
            4: [(0.59, 0.15), (0.77, 0.15), (0.77, 0.55), (0.59, 0.55)],
            5: [(0.78, 0.15), (0.98, 0.15), (0.98, 0.55), (0.78, 0.55)],
        }
        # Her masanın üzerinde anlık tespit edilen eşyaların hafızası
        self.desk_items: Dict[int, List[str]] = {d_id: [] for d_id in range(1, 6)}

    def update_desk_polygons(self, new_polygons: Dict[int, List[Tuple[float, float]]]):
        """Frontend veya config dosyasından gelen güncel normalize masa poligonlarını yükler."""
        for desk_id, poly in new_polygons.items():
            if 1 <= desk_id <= 5 and len(poly) >= 3:
                self.desk_polygons[desk_id] = poly

    @staticmethod
    def _point_in_polygon(x: float, y: float, polygon: List[Tuple[float, float]]) -> bool:
        """Ray-Casting algoritması ile (x, y) noktasının poligon içinde olup olmadığını hesaplar."""
        inside = False
        n = len(polygon)
        p1x, p1y = polygon[0]
        for i in range(1, n + 1):
            p2x, p2y = polygon[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y
        return inside

    def find_desk_for_anchor(self, anchor_norm: List[float]) -> Optional[int]:
        """Verilen [x, y] normalize noktasının hangi masanın poligonuna düştüğünü bulur."""
        if len(anchor_norm) < 2:
            return None
        ax, ay = anchor_norm[0], anchor_norm[1]
        for desk_id, poly in self.desk_polygons.items():
            if self._point_in_polygon(ax, ay, poly):
                return desk_id
        return None

    def map_frame_to_desks(self, frame: VisionFramePayload) -> Dict[int, Dict[str, Any]]:
        """
        Gelen karedeki tüm tespitleri (person ve item) 5 masaya dağıtır.
        Dönüş: {1: {'person_detected': True, 'items': ['laptop', 'bottle']}, ...}
        """
        desk_results: Dict[int, Dict[str, Any]] = {
            d_id: {"person_detected": False, "items": []} for d_id in range(1, 6)
        }

        for det in frame.detections:
            matched_desk = self.find_desk_for_anchor(det.anchor_norm)
            if matched_desk is None:
                continue

            if det.category == "person":
                desk_results[matched_desk]["person_detected"] = True
            elif det.category == "item":
                desk_results[matched_desk]["items"].append(det.label)

        # Son tespit edilen eşyaları hafızada tut
        for d_id in range(1, 6):
            self.desk_items[d_id] = desk_results[d_id]["items"]

        return desk_results