from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_NAME: str = "Antalya Talep Radarı"
    DEBUG: bool = True

    # OpenSky Network API (ücretsiz, key gerektirmez)
    OPENSKY_BASE_URL: str = "https://opensky-network.org/api"

    # Open-Meteo API (ücretsiz, key gerektirmez)
    OPENMETEO_BASE_URL: str = "https://api.open-meteo.com/v1/forecast"

    # Antalya Havalimanı koordinatları
    AYT_LAT: float = 36.8987
    AYT_LON: float = 30.8005
    AYT_RADIUS_KM: float = 50  # 50km yarıçap içinde inen uçuşlar

    # Antalya bölgeleri (hava durumu için)
    REGIONS: dict = {
        "muratpasa": {"name": "Muratpaşa (Merkez)", "lat": 36.8841, "lon": 30.7056},
        "konyaalti": {"name": "Konyaaltı", "lat": 36.8606, "lon": 30.6375},
        "lara": {"name": "Lara", "lat": 36.8550, "lon": 30.8030},
    }

    # Pik saat ayarları
    REFRESH_INTERVAL_SECONDS: int = 300  # 5 dakika
    FLIGHT_LOOKAHEAD_HOURS: int = 2
    WEATHER_LOOKAHEAD_HOURS: int = 3
    HIGH_DEMAND_THRESHOLD: int = 3  # 30dk dilimde 3+ uçak = yüksek talep
    FLIGHT_EXIT_BUFFER_MINUTES: int = 20  # İniş + 20dk = terminal çıkış

    # CORS
    ALLOWED_ORIGINS: list = ["*"]

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    return Settings()