# Antalya Canlı Talep ve Yolcu Akışı Radarı

Antalya'da çalışan taksi/sürücüler için mobil öncelikli, karanlık modda tasarlanmış akıllı talep radarı.

## Özellikler

- 🛫 **Canlı Uçuş Takibi**: Antalya Havalimanı (AYT) önümüzdeki 2 saatlik iç/dış hat uçuşları
- 🌧️ **Hava Durumu & Yağış Radarı**: Open-Meteo ile 3 saatlik yağış ihtimali
- ⏰ **Akıllı Pik Saat Motoru**: AVM, üni, hastane, gece yaşam çıkış saatleri
- 📍 **Konum Bazlı Yönlendirme**: GPS ile en yakın yüksek talep bölgesi
- 🔊 **Sesli Uyarılar**: Yüksek talep alarmında sesli bildirim
- 🔄 **Otomatik Yenileme**: Her 5 dakikada bir veri güncelleme

## Kurulum (Yerel)

```bash
# 1. Depoyu klonlayın
cd AntalyaRadar

# 2. Sanal ortam oluşturun
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux/Mac

# 3. Bağımlılıkları yükleyin
pip install -r requirements.txt

# 4. Uygulamayı başlatın
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 5. Tarayıcıda açın
# http://localhost:8000
```

## Deploy (Render.com - Ücretsiz)

1. **GitHub'a pushlayın**
2. **Render.com'da** "New Web Service" → GitHub repo bağlayın
3. **Ayarlar:**
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Environment: Python 3.11+
4. **Deploy** - Ücretsiz tier 750 ay saat verir

## Deploy (Railway - Ücretsiz)

1. **Railway.app** → "New Project" → "Deploy from GitHub"
2. Repo seçin, otomatik `Dockerfile` veya `nixpacks` algılar
3. `$PORT` ortam değişkeni otomatik eklenir
4. Deploy - Ücretsiz tier $5 kredi/ay

## Proje Yapısı

```
AntalyaRadar/
├── app/
│   ├── main.py              # FastAPI uygulaması
│   ├── config.py            # Ayarlar
│   ├── services/
│   │   ├── flights.py       # Uçuş verisi çekme
│   │   ├── weather.py       # Hava durumu
│   │   ├── peaks.py         # Pik saat motoru
│   │   └── decisions.py     # Karar motoru
│   ├── models/
│   │   └── schemas.py       # Pydantic modelleri
│   └── static/
│       ├── index.html       # Ana sayfa
│       ├── style.css        # Stillendirme
│       └── app.js           # Frontend mantığı
├── requirements.txt
└── README.md
```

## API Endpoints

| Endpoint | Açıklama |
|----------|----------|
| `GET /` | Ana arayüz |
| `GET /api/flights` | AYT uçuş verileri |
| `GET /api/weather` | Hava durumu |
| `GET /api/peaks` | Pik saatler & etkinlikler |
| `GET /api/decision` | Akıllı karar kutusu |
| `POST /api/events` | Manuel etkinlik ekle |
| `DELETE /api/events/{id}` | Etkinlik sil |

## Veri Kaynakları (API Key Gerektirmez)

- **Uçuşlar**: OpenSky Network (açık kaynak)
- **Hava**: Open-Meteo (ücretsiz, key yok)
- **Pik Saatler**: Yerel hesaplama + kullanıcı girişleri

## Lisans

MIT