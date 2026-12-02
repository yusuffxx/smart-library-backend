import sqlite3
from datetime import datetime
from typing import Dict, Any, List
from collections import Counter
from app.database import DB_PATH

class OccupancyAnalyticsEngine:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def get_analytics_summary(self) -> Dict[str, Any]:
        """Veritabanındaki tüm log ve ihlal kayıtlarını analiz ederek özet rapor üretir."""
        conn = self._get_connection()
        cursor = conn.cursor()

        # Tablo kolon isimlerini dinamik kontrol et (previous_state / new_state uyumluluğu)
        cursor.execute("PRAGMA table_info(state_transition_logs)")
        log_cols = [col["name"] for col in cursor.fetchall()]
        target_state_col = "new_state" if "new_state" in log_cols else "to_state"
        time_col = "created_at" if "created_at" in log_cols else "timestamp"

        # 1. Tüm durum geçiş loglarını kronolojik olarak çek
        cursor.execute(f"""
            SELECT desk_id, {target_state_col} AS state_val, {time_col} AS ts_val
            FROM state_transition_logs
            ORDER BY {time_col} ASC
        """)
        logs = cursor.fetchall()

        # 2. Tüm 30 dk ihlal kayıtlarını çek
        cursor.execute("SELECT desk_id FROM violation_records")
        violations = cursor.fetchall()
        conn.close()

        # --- METRİK 1: EN YOĞUN ÇALIŞMA SAATLERİ (PEAK STUDY HOURS) ---
        hourly_counts = Counter()
        for row in logs:
            if row["state_val"] == "OCCUPIED":
                try:
                    dt = datetime.fromisoformat(str(row["ts_val"]))
                    hour_label = f"{dt.hour:02d}:00 - {(dt.hour + 1) % 24:02d}:00"
                    hourly_counts[hour_label] += 1
                except ValueError:
                    continue

        peak_hours: List[Dict[str, Any]] = [
            {"hour_range": hour, "session_count": count}
            for hour, count in hourly_counts.most_common(5)
        ]

        # --- METRİK 2: ORTALAMA MASA KULLANIM SÜRESİ (DAKİKA) ---
        active_sessions: Dict[int, datetime] = {}
        completed_durations_minutes: List[float] = []

        for row in logs:
            desk_id = row["desk_id"]
            to_state = row["state_val"]
            try:
                ts = datetime.fromisoformat(str(row["ts_val"]))
            except ValueError:
                continue

            if to_state == "OCCUPIED":
                if desk_id not in active_sessions:
                    active_sessions[desk_id] = ts
            elif to_state in ("VACANT", "VACANT_30MIN"):
                if desk_id in active_sessions:
                    start_ts = active_sessions.pop(desk_id)
                    duration_min = max(0.0, (ts - start_ts).total_seconds() / 60.0)
                    completed_durations_minutes.append(duration_min)

        total_sessions = sum(hourly_counts.values())
        avg_usage_minutes = (
            round(sum(completed_durations_minutes) / len(completed_durations_minutes), 2)
            if completed_durations_minutes
            else 0.0
        )

        # --- METRİK 3: 30 DAKİKALIK MASA BOŞALTMA (İHLAL) ORANLARI ---
        total_auto_releases = len(violations)
        desk_violation_counts = Counter(row["desk_id"] for row in violations)

        release_rate_percentage = (
            round((total_auto_releases / total_sessions) * 100.0, 2)
            if total_sessions > 0
            else 0.0
        )

        violations_by_desk = {
            f"desk_{d_id}": desk_violation_counts.get(d_id, 0)
            for d_id in range(1, 6)
        }

        return {
            "total_recorded_sessions": total_sessions,
            "completed_sessions": len(completed_durations_minutes),
            "average_usage_minutes": avg_usage_minutes,
            "total_30min_auto_releases": total_auto_releases,
            "release_rate_percentage": release_rate_percentage,
            "peak_study_hours": peak_hours,
            "violations_by_desk": violations_by_desk,
        }