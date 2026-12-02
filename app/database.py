import sqlite3
from pathlib import Path
from datetime import datetime

# Veritabanı dosyası ana klasörde (backend/smart_library.db) oluşacak
DB_PATH = Path(__file__).resolve().parent.parent / "smart_library.db"

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # Satırları sütun adıyla okuyabilmek için
    return conn

def init_db():
    """4 temel tabloyu oluşturur ve 5 masayı başlangıç verisi olarak ekler."""
    conn = get_connection()
    cursor = conn.cursor()

    # 1. Masalar Tablosu (En fazla 5 masa)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS desks (
        desk_id INTEGER PRIMARY KEY CHECK (desk_id BETWEEN 1 AND 5),
        current_state TEXT NOT NULL,
        last_state_change TEXT NOT NULL,
        away_since TEXT
    )
    """)

    # 2. Durum Geçiş Kayıtları (State Transition Logs)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS state_transition_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        desk_id INTEGER NOT NULL,
        old_state TEXT NOT NULL,
        new_state TEXT NOT NULL,
        reason TEXT,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (desk_id) REFERENCES desks(desk_id)
    )
    """)

    # 3. 30 Dakikalık İhlal Kayıtları (30-Minute Violation Records)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS violation_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        desk_id INTEGER NOT NULL,
        away_started_at TEXT NOT NULL,
        violated_at TEXT NOT NULL,
        absence_duration_minutes INTEGER DEFAULT 30,
        FOREIGN KEY (desk_id) REFERENCES desks(desk_id)
    )
    """)

    # 4. Günlük Kullanım İstatistikleri (Daily Usage Statistics)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS daily_usage_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        desk_id INTEGER NOT NULL,
        total_occupied_minutes INTEGER DEFAULT 0,
        session_count INTEGER DEFAULT 0,
        violation_count INTEGER DEFAULT 0,
        UNIQUE(date, desk_id),
        FOREIGN KEY (desk_id) REFERENCES desks(desk_id)
    )
    """)

    # 5 masayı başlangıçta VACANT (Boş) olarak ekle (zaten varsa atla)
    now_iso = datetime.now().isoformat()
    for desk_id in range(1, 6):
        cursor.execute("""
        INSERT OR IGNORE INTO desks (desk_id, current_state, last_state_change, away_since)
        VALUES (?, 'VACANT', ?, NULL)
        """, (desk_id, now_iso))

    conn.commit()
    conn.close()
    print(f"[DB] SQLite veritabanı ve 4 tablo başarıyla hazırlandı: {DB_PATH.name}")

def log_state_transition(desk_id: int, old_state: str, new_state: str, reason: str, away_since: str = None):
    """Durum değişikliğini hem logs tablosuna yazar hem de desks tablosunu günceller."""
    conn = get_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().isoformat()

    cursor.execute("""
    UPDATE desks
    SET current_state = ?, last_state_change = ?, away_since = ?
    WHERE desk_id = ?
    """, (new_state, now_iso, away_since, desk_id))

    cursor.execute("""
    INSERT INTO state_transition_logs (desk_id, old_state, new_state, reason, timestamp)
    VALUES (?, ?, ?, ?, ?)
    """, (desk_id, old_state, new_state, reason, now_iso))

    # Eğer 30 dakikalık ihlal gerçekleştiyse violation_records tablosuna da kaydet
    if new_state == "VACANT_30MIN":
        cursor.execute("""
        INSERT INTO violation_records (desk_id, away_started_at, violated_at, absence_duration_minutes)
        VALUES (?, ?, ?, 30)
        """, (desk_id, away_since or now_iso, now_iso))

    conn.commit()
    conn.close()