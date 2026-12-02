# 📚 Smart Library – Backend & Automated State Management System

5 masalık akıllı kütüphane doluluk takibi, ihlal yönetimi (20 dk uyarı / 30 dk otomatik boşaltma), gerçek zamanlı WebSocket bildirimleri ve analitik raporlama sunan **FastAPI** tabanlı backend servisidir.

---

## 🚀 Özellikler

- **5 Masa Durum Makinesi (`State Machine`):** `VACANT`, `OCCUPIED`, `AWAY_20MIN`, `ALERTED_DESK`, `VACANT_30MIN` durumları arasında otomatik geçiş.
- **Titreme & Yanlış Algılama Filtresi (`Debounce`):** Kameranın anlık kesintilerini veya öğrencinin kısa süreli eğilme/hareketlerini filtreleyen **15 saniyelik** tolerans penceresi.
- **Asenkron Sayaç Motoru (`Timer Engine`):** 5 masa için birbirinden bağımsız arka plan sayaçları (20. dakikada uyarı, 30. dakikada masayı otomatik boşa çıkarma).
- **Computer Vision Entegrasyonu (`Vision Bridge`):** YOLOE + SAHI modelinden gelen normalize `anchor_norm` koordinatlarını Ray-Casting (Point-in-Polygon) algoritmasıyla 5 masaya eşleştirme ve kişisel eşyaları (`laptop`, `backpack`, `jacket` vb.) takip etme.
- **Gerçek Zamanlı Canlı Akış (`WebSocket`):** Masa durumu değişikliklerini ve 20/30 dk popup uyarılarını Frontend dashboard'a anında iletme.
- **Analitik Motoru (`Analytics Engine`):** En yoğun çalışma saatleri, ortalama masa kullanım süresi ve 30 dk ihlal oranlarının SQLite üzerinden raporlanması.

---

## 📁 Proje Klasör Yapısı

```text
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI ana sunucu ve tüm API/WebSocket uç noktaları
│   ├── state_machine.py         # 5 masa durum geçiş mantığı
│   ├── schemas.py               # Pydantic JSON veri doğrulama modelleri
│   ├── database.py              # SQLite veritabanı ve 4 tablo kurulumu
│   ├── timer_engine.py          # Asenkron 20 dk / 30 dk arka plan sayaçları
│   ├── debounce.py              # 15 saniyelik false-drop filtreleme modülü
│   ├── notification_service.py  # Uyarı üretimi ve okundu (acknowledge) yönetimi
│   ├── websocket_manager.py     # Canlı dashboard WebSocket bağlantı yöneticisi
│   ├── analytics_engine.py      # Yoğunluk, kullanım süresi ve ihlal analitiği
│   └── vision_bridge.py         # Vision JSON çıktısını 5 masa poligonuna dağıtan köprü
├── docs/
│   ├── architecture.md          # Sistem mimarisi ve durum diyagramı
│   ├── api_specification.md     # JSON veri sözleşmeleri
│   └── database_schema.md       # SQLite tablo yapıları
├── requirements.txt             # Python bağımlılık listesi
├── smart_library.db             # SQLite veritabanı dosyası (ilk çalışmada otomatik oluşur)
└── README.md                    # Kurulum ve entegrasyon rehberi
```

---

## 🛠️ Kurulum ve Çalıştırma

### 1. Sanal Ortam (Virtual Environment) Oluşturma
Proje klasörünün (`backend/`) içinde terminali açın ve sanal ortamı kurun:

```powershell
# Sanal ortamı oluştur
python -m venv venv

# Aktif et (Windows PowerShell)
.\venv\Scripts\activate
```

### 2. Gerekli Kütüphaneleri Yükleme
```powershell
pip install -r requirements.txt
```

### 3. Sunucuyu Başlatma
Aynı ağdaki diğer cihazların (Vision kamerası ve Frontend) erişebilmesi için `--host 0.0.0.0` ile başlatın:

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
* **Canlı API Dokümantasyonu (Swagger UI):** `http://localhost:8000/docs`

---

## 🔗 Ekip Entegrasyon Noktaları

### 👁️ Computer Vision Ekibi İçin (Webhook)
Vision modülü 1 FPS hızında tespit sonuçlarını aşağıdaki adrese `POST` etmelidir:
* **Endpoint:** `POST http://<BACKEND_IP>:8000/api/vision/detections`
* **Örnek Çalıştırma Komutu:**
  ```powershell
  python main.py --source 0 --webhook http://localhost:8000/api/vision/detections --show
  ```
* **Poligon Güncelleme:** Kamera açısına göre masa koordinatları değişirse `POST /api/desks/polygons` üzerinden `0..1` normalize poligon köşeleri güncellenebilir.

### 💻 Frontend Dashboard Ekibi İçin (REST & WebSocket)
* **Canlı Durum ve Uyarı Akışı (WebSocket):**
  `ws://<BACKEND_IP>:8000/ws/alerts`
  * Bağlantı anında `INITIAL_STATE` (5 masanın durumu) gönderilir.
  * Masa değişimlerinde `DESK_UPDATE`, 20/30 dk uyarılarında `NEW_ALERT` event'i yayınlanır.
* **REST API Uç Noktaları:**
  * `GET /api/desks` — 5 masanın anlık durumunu ve kalan süresini döner.
  * `GET /api/stats` — Dolu, boş, 20 dk beklemede ve uyarılmış masa sayılarını döner.
  * `GET /api/alerts` — Aktif ve geçmiş uyarı bildirimlerini listeler.
  * `POST /api/alerts/{alert_id}/acknowledge` — Dashboard'da görülen bildirimi okundu işaretler.
  * `GET /api/analytics` — Yoğun saatler, ortalama kullanım süresi ve ihlal oranlarını döner.