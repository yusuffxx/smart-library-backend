
import os
import json
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional
from collections import deque

CONFIG_FILE_PATH = "desks_config.json"
TR_TZ = timezone(timedelta(hours=3))


class FrontendLiveEngine:
    def __init__(self, limit_sec: int = 1800, grace_absent: float = 12.0, grace_present: float = 4.0):
        self.limit_sec = limit_sec
        self.grace_absent = grace_absent
        self.grace_present = grace_present
        self.image_size = [1920, 1080]
        self.desks_config: List[Dict[str, Any]] = []
        self.desks_state: Dict[int, Dict[str, Any]] = {}
        self.latest_boxes: List[Dict[str, Any]] = []
        self.events: deque = deque(maxlen=50)
        self.history: deque = deque(maxlen=1440)
        self._event_counter = 1
        self._last_history_minute: Optional[str] = None

        self._load_or_init_config()

    def _now_tr(self) -> datetime:
        return datetime.now(TR_TZ)

    def _load_or_init_config(self):
        """Kayıtlı desks_config.json varsa yükler, yoksa varsayılan 5 masayı oluşturur."""
        if os.path.exists(CONFIG_FILE_PATH):
            try:
                with open(CONFIG_FILE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.image_size = data.get("image_size", [1920, 1080])
                    self.desks_config = data.get("desks", [])
            except Exception:
                self.desks_config = []

        if not self.desks_config:
            self.desks_config = [
                {
                    "id": i,
                    "name": f"Masa {i}",
                    "map": {"row": 0, "col": i - 1},
                    "polygon": [
                        [int(40 + (i - 1) * 370), 200],
                        [int(380 + (i - 1) * 370), 200],
                        [int(380 + (i - 1) * 370), 600],
                        [int(40 + (i - 1) * 370), 600],
                    ],
                }
                for i in range(1, 6)
            ]
            self._save_config_file()

        self._sync_desks_state()

    def _save_config_file(self):
        with open(CONFIG_FILE_PATH, "w", encoding="utf-8") as f:
            json.dump(
                {"image_size": self.image_size, "desks": self.desks_config},
                f,
                indent=2,
                ensure_ascii=False,
            )

    def _sync_desks_state(self):
        """Yapılandırmadaki her masa için başlangıç durum sözlüğünü hazırlar."""
        now = self._now_tr()
        new_states = {}
        for d in self.desks_config:
            d_id = d["id"]
            if d_id in self.desks_state:
                new_states[d_id] = self.desks_state[d_id]
                new_states[d_id]["name"] = d.get("name", f"Masa {d_id}")
            else:
                new_states[d_id] = {
                    "id": d_id,
                    "name": d.get("name", f"Masa {d_id}"),
                    "state": "BOS",
                    "person": False,
                    "items": [],
                    "state_started_at": now,
                    "mola_started_at": None,
                    "present_candidate_since": None,
                    "absent_candidate_since": None,
                    "ignore_items_until_change": False,
                }
        self.desks_state = new_states

    def get_config(self) -> Dict[str, Any]:
        return {"image_size": self.image_size, "desks": self.desks_config}

    def update_config(
        self,
        desks: List[Dict[str, Any]],
        limit: Optional[int] = None,
        image_size: Optional[List[int]] = None,
    ):
        self.desks_config = desks
        if limit is not None and limit > 0:
            self.limit_sec = limit
        if image_size and len(image_size) == 2:
            self.image_size = image_size
        self._save_config_file()
        self._sync_desks_state()

    @staticmethod
    def _point_in_polygon(x: float, y: float, polygon: List[List[float]]) -> bool:
        inside = False
        n = len(polygon)
        if n < 3:
            return False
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

    def _record_event(self, desk_id: int, desk_name: str, from_state: str, to_state: str, items: List[str]):
        self.events.appendleft({
            "id": self._event_counter,
            "timestamp": self._now_tr().isoformat(timespec="seconds"),
            "desk_id": desk_id,
            "desk_name": desk_name,
            "from": from_state,
            "to": to_state,
            "items": list(items),
        })
        self._event_counter += 1

    def reset_desk(self, desk_id: int) -> bool:
        """Görevli 'Masayı Boşalt' butonuna bastığında masayı sıfırlar."""
        if desk_id not in self.desks_state:
            return False
        d = self.desks_state[desk_id]
        old_state = d["state"]
        now = self._now_tr()
        d["state"] = "BOS"
        d["state_started_at"] = now
        d["mola_started_at"] = None
        d["present_candidate_since"] = None
        d["absent_candidate_since"] = None
        d["ignore_items_until_change"] = True
        self._record_event(desk_id, d["name"], old_state, "RESET", d["items"])
        return True

    def process_detections(self, frame_dict: Dict[str, Any]):
        """Dilara'nın Vision modülünden gelen 1 FPS kareyi Ömer'in kurallarına göre işler."""
        now = self._now_tr()
        img_sz = frame_dict.get("image_size", {})
        if "width" in img_sz and "height" in img_sz:
            self.image_size = [img_sz["width"], img_sz["height"]]

        detections = frame_dict.get("detections", [])
        self.latest_boxes = [
            {
                "category": det.get("category"),
                "label": det.get("label"),
                "confidence": det.get("confidence"),
                "bbox": det.get("bbox"),
            }
            for det in detections
        ]

        per_desk_person = {d["id"]: False for d in self.desks_config}
        per_desk_items: Dict[int, List[str]] = {d["id"]: [] for d in self.desks_config}

        for det in detections:
            bbox = det.get("bbox", [])
            if len(bbox) < 4:
                continue
            x1, y1, x2, y2 = bbox[0], bbox[1], bbox[2], bbox[3]
            cx = (x1 + x2) / 2.0
            cat = det.get("category")

            if cat == "person":
                cy = y1 + 0.75 * (y2 - y1)
            else:
                cy = y1 + 0.72 * (y2 - y1)

            for d_cfg in self.desks_config:
                if self._point_in_polygon(cx, cy, d_cfg.get("polygon", [])):
                    d_id = d_cfg["id"]
                    if cat == "person":
                        per_desk_person[d_id] = True
                    elif cat == "item":
                        per_desk_items[d_id].append(det.get("label", "item"))
                    break

        for d_id, d in self.desks_state.items():
            raw_person = per_desk_person.get(d_id, False)
            raw_items = per_desk_items.get(d_id, [])
            d["items"] = raw_items

            if d["ignore_items_until_change"] and not raw_items:
                d["ignore_items_until_change"] = False

            if d["ignore_items_until_change"]:
                effective_items = []
            else:
                effective_items = raw_items

            if raw_person:
                d["absent_candidate_since"] = None
                if not d["person"]:
                    if d["present_candidate_since"] is None:
                        d["present_candidate_since"] = now
                    elif (now - d["present_candidate_since"]).total_seconds() >= self.grace_present:
                        d["person"] = True
                        d["present_candidate_since"] = None
                        d["ignore_items_until_change"] = False
                        if d["state"] != "DOLU":
                            old = d["state"]
                            d["state"] = "DOLU"
                            d["state_started_at"] = now
                            d["mola_started_at"] = None
                            self._record_event(d_id, d["name"], old, "DOLU", raw_items)
            else:
                d["present_candidate_since"] = None
                if d["person"]:
                    if d["absent_candidate_since"] is None:
                        d