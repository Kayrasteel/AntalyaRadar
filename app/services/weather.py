import httpx
from datetime import datetime, timedelta, timezone
from typing import List, Dict
import logging

from app.config import get_settings
from app.models.schemas import WeatherPoint, RegionWeather

logger = logging.getLogger(__name__)
settings = get_settings()


class WeatherService:
    def __init__(self):
        self.base_url = settings.OPENMETEO_BASE_URL
        self.regions = settings.REGIONS
        self.lookahead_hours = settings.WEATHER_LOOKAHEAD_HOURS

    async def fetch_weather(self) -> Dict[str, RegionWeather]:
        """Tüm bölgeler için hava durumu çek"""
        results = {}

        for region_key, region_info in self.regions.items():
            weather = await self._fetch_region_weather(region_key, region_info)
            results[region_key] = weather

        return results

    async def _fetch_region_weather(self, region_key: str, region_info: dict) -> RegionWeather:
        """Tek bir bölge için hava durumu çek"""
        try:
            params = {
                "latitude": region_info["lat"],
                "longitude": region_info["lon"],
                "hourly": "precipitation_probability,precipitation,temperature_2m,weathercode",
                "timezone": "Europe/Istanbul",
                "forecast_hours": self.lookahead_hours,
            }

            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(self.base_url, params=params)
                response.raise_for_status()
                data = response.json()

            hourly = data.get("hourly", {})
            times = hourly.get("time", [])
            precip_probs = hourly.get("precipitation_probability", [])
            precipitations = hourly.get("precipitation", [])
            temperatures = hourly.get("temperature_2m", [])
            weather_codes = hourly.get("weathercode", [])

            forecast = []
            rain_alert = False
            rain_start_time = None

            for i, time_str in enumerate(times):
                dt = datetime.fromisoformat(time_str).replace(tzinfo=timezone.utc)
                prob = precip_probs[i] if i < len(precip_probs) else 0
                precip = precipitations[i] if i < len(precipitations) else 0
                temp = temperatures[i] if i < len(temperatures) else 0
                code = weather_codes[i] if i < len(weather_codes) else 0

                is_rain = self._is_rainy(code, prob, precip)

                point = WeatherPoint(
                    time=dt,
                    precipitation_probability=prob,
                    precipitation=precip,
                    temperature=temp,
                    weather_code=code,
                    is_rain=is_rain,
                )
                forecast.append(point)

                # İlk yağış başlangıcı
                if is_rain and not rain_alert:
                    rain_alert = True
                    rain_start_time = dt

            # Şu anki hava (ilk öğe)
            current = forecast[0] if forecast else WeatherPoint(
                time=datetime.now(timezone.utc),
                precipitation_probability=0,
                precipitation=0,
                temperature=0,
                weather_code=0,
            )

            return RegionWeather(
                region_name=region_info["name"],
                lat=region_info["lat"],
                lon=region_info["lon"],
                current=current,
                forecast=forecast,
                rain_alert=rain_alert,
                rain_start_time=rain_start_time,
            )

        except Exception as e:
            logger.error(f"Hava durumu çekme hatası ({region_key}): {e}")
            return self._get_mock_weather(region_key, region_info)

    def _is_rainy(self, weather_code: int, prob: float, precip: float) -> bool:
        """Open-Meteo weather code'a göre yağmur mu?"""
        # Weather codes: https://open-meteo.com/en/docs
        # 51,53,55 = drizzle; 61,63,65 = rain; 80,81,82 = rain showers
        rainy_codes = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
        return weather_code in rainy_codes or prob >= 50 or precip > 0.1

    def _get_mock_weather(self, region_key: str, region_info: dict) -> RegionWeather:
        """Mock hava durumu verisi"""
        now = datetime.now(timezone.utc)
        forecast = []

        for i in range(self.lookahead_hours + 1):
            dt = now + timedelta(hours=i)
            # Her 3 saatte bir yağmur simülasyonu
            is_rain = (i % 3 == 0)
            forecast.append(WeatherPoint(
                time=dt,
                precipitation_probability=70 if is_rain else 10,
                precipitation=2.5 if is_rain else 0,
                temperature=22 + (i % 5),
                weather_code=61 if is_rain else 0,
                is_rain=is_rain,
            ))

        rain_start = None
        for f in forecast:
            if f.is_rain:
                rain_start = f.time
                break

        return RegionWeather(
            region_name=region_info["name"],
            lat=region_info["lat"],
            lon=region_info["lon"],
            current=forecast[0],
            forecast=forecast,
            rain_alert=rain_start is not None,
            rain_start_time=rain_start,
        )


weather_service = WeatherService()