from datetime import datetime, timedelta, timezone
from typing import Optional, List, Tuple
import math
import logging

from app.config import get_settings
from app.models.schemas import (
    DecisionBox, Flight, FlightDensityAlert, RegionWeather, PeakPeriod
)
from app.services.flights import flight_service
from app.services.weather import weather_service
from app.services.peaks import peak_service

logger = logging.getLogger(__name__)
settings = get_settings()


class DecisionEngine:
    # Önemli konumlar (lat, lon, name)
    KEY_LOCATIONS = {
        "ayt": (36.8987, 30.8005, "Antalya Havalimanı"),
        "markantalya": (36.8889, 30.7056, "MarkAntalya AVM"),
        "terracity": (36.8945, 30.7012, "TerraCity AVM"),
        "mallofantalya": (36.9156, 30.6889, "Mall of Antalya"),
        "akdeniz_uni": (36.8956, 30.6389, "Akdeniz Üniversitesi"),
        "hospital": (36.9356, 30.6789, "Antalya Eğitim Araştırma Hastanesi"),
        "kaleici": (36.8871, 30.7033, "Kaleiçi"),
        "lara_beach": (36.8550, 30.8030, "Lara Sahil"),
        "konyaalti_beach": (36.8606, 30.6375, "Konyaaltı Sahil"),
        "cam_piramit": (36.8889, 30.7056, "Cam Piramit Kongre Merkezi"),
        "antalya_spor": (36.9012, 30.6895, "Antalya Spor Salonu"),
        "corendon_park": (36.8987, 30.7900, "Corendon Airlines Park"),
    }

    def __init__(self):
        pass

    def calculate_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Haversine formula ile iki koordinat arası mesafe (km)"""
        R = 6371  # Dünya yarıçapı km
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = (math.sin(dlat/2) ** 2 +
             math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
             math.sin(dlon/2) ** 2)
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
        return R * c

    def find_nearest_location(self, user_lat: float, user_lon: float) -> Tuple[str, float]:
        """Kullanıcının en yakın olduğu önemli nokta"""
        min_dist = float('inf')
        nearest = "ayt"
        for key, (lat, lon, name) in self.KEY_LOCATIONS.items():
            dist = self.calculate_distance(user_lat, user_lon, lat, lon)
            if dist < min_dist:
                min_dist = dist
                nearest = key
        return nearest, min_dist

    async def generate_decision(
        self,
        user_lat: Optional[float] = None,
        user_lon: Optional[float] = None
    ) -> DecisionBox:
        """Ana karar kutusunu oluştur"""
        now = datetime.now(timezone.utc)
        local_now = datetime.now()  # Yerel zaman (Türkiye UTC+3)

        # Tüm verileri topla
        flights_data = await flight_service.get_flights_with_alerts()
        weather_data = await weather_service.fetch_weather()
        peak_periods = peak_service.get_all_peak_periods()

        # 1. ÖNCELİK 1: Yüksek talep uçuş alarmı (önümüzdeki 30-60 dk)
        high_demand = flights_data.get("high_demand_slots", [])
        if high_demand:
            next_alert = high_demand[0]
            # En yakın yüksek talep slotu
            for alert in high_demand:
                slot_start = datetime.strptime(alert.time_slot.split("-")[0], "%H:%M").replace(
                    year=local_now.year, month=local_now.month, day=local_now.day
                )
                if slot_start > local_now:
                    next_alert = alert
                    break

            if user_lat and user_lon:
                dist_to_ayt = self.calculate_distance(user_lat, user_lon, *self.KEY_LOCATIONS["ayt"][:2])
                return DecisionBox(
                    title="🔴 YÜKSEK TALEP ALARMI",
                    message=f"{next_alert.time_slot} diliminde {next_alert.flight_count} uçak yolcusu çıkacak",
                    action="navigate",
                    target_lat=self.KEY_LOCATIONS["ayt"][0],
                    target_lon=self.KEY_LOCATIONS["ayt"][1],
                    distance_km=round(dist_to_ayt, 1),
                    urgency="critical",
                    timestamp=now,
                )
            else:
                return DecisionBox(
                    title="🔴 YÜKSEK TALEP ALARMI",
                    message=f"{next_alert.time_slot} diliminde {next_alert.flight_count} uçak yolcusu çıkacak - Havalimanı çemberine yönelin",
                    action="prepare",
                    target_lat=self.KEY_LOCATIONS["ayt"][0],
                    target_lon=self.KEY_LOCATIONS["ayt"][1],
                    urgency="critical",
                    timestamp=now,
                )

        # 2. ÖNCELİK 2: Yaklaşan yağmur uyarısı
        for region_key, weather in weather_data.items():
            if weather.rain_alert and weather.rain_start_time:
                rain_in_minutes = int((weather.rain_start_time - now).total_seconds() / 60)
                if 0 <= rain_in_minutes <= 60:  # Önümüzdeki 1 saatte yağmur
                    if user_lat and user_lon:
                        dist = self.calculate_distance(user_lat, user_lon, weather.lat, weather.lon)
                        return DecisionBox(
                            title="🌧️ YAĞMUR UYARISI",
                            message=f"{weather.region_name} bölgesinde {rain_in_minutes} dk içinde yağmur başlıyor - Açık alandan uzaklaşın",
                            action="navigate",
                            target_lat=weather.lat,
                            target_lon=weather.lon,
                            distance_km=round(dist, 1),
                            urgency="high",
                            timestamp=now,
                        )
                    else:
                        return DecisionBox(
                            title="🌧️ YAĞMUR UYARISI",
                            message=f"{weather.region_name} bölgesinde {rain_in_minutes} dk içinde yağmur başlıyor",
                            action="prepare",
                            target_lat=weather.lat,
                            target_lon=weather.lon,
                            urgency="high",
                            timestamp=now,
                        )

        # 3. ÖNCELİK 3: Kullanıcı konumuna göre en yakın pik dönem
        if user_lat and user_lon and peak_periods:
            nearest_peak = None
            min_dist = float('inf')

            for peak in peak_periods:
                # Peak lokasyonunu anahtar kelimelerle eşleştir
                peak_location = self._match_location(peak.location)
                if peak_location:
                    lat, lon, _ = self.KEY_LOCATIONS[peak_location]
                    dist = self.calculate_distance(user_lat, user_lon, lat, lon)
                    if dist < min_dist and peak.end_time > local_now:
                        min_dist = dist
                        nearest_peak = peak

            if nearest_peak and min_dist < 10:  # 10km içindeyse
                time_until = int((nearest_peak.start_time - local_now).total_seconds() / 60)
                if time_until <= 60:  # 1 saat içinde başlıyorsa
                    return DecisionBox(
                        title="🎯 ŞU ANKİ HEDEF",
                        message=f"{nearest_peak.location} ({min_dist:.1f} km) - {nearest_peak.description}",
                        action="navigate",
                        target_lat=self.KEY_LOCATIONS[self._match_location(nearest_peak.location)][0],
                        target_lon=self.KEY_LOCATIONS[self._match_location(nearest_peak.location)][1],
                        distance_km=round(min_dist, 1),
                        urgency="high" if nearest_peak.intensity == "high" else "medium",
                        timestamp=now,
                    )

        # 4. ÖNCELİK 4: Havalimanı yaklaşan uçuşlar (normal yoğunluk)
        upcoming_flights = flights_data.get("flights", [])
        if upcoming_flights:
            # Önümüzdeki 1 saatte terminal çıkışı olan uçuşlar
            soon_flights = [
                f for f in upcoming_flights
                if f.terminal_exit_estimate and
                now < f.terminal_exit_estimate <= now + timedelta(hours=1)
            ]
            if soon_flights:
                count = len(soon_flights)
                if user_lat and user_lon:
                    dist_to_ayt = self.calculate_distance(user_lat, user_lon, *self.KEY_LOCATIONS["ayt"][:2])
                    return DecisionBox(
                        title="✈️ HAZIRLIK",
                        message=f"{int((soon_flights[0].terminal_exit_estimate - now).total_seconds() / 60)} dk sonra AYT'de {count} yolcu çıkacak",
                        action="navigate" if dist_to_ayt < 15 else "prepare",
                        target_lat=self.KEY_LOCATIONS["ayt"][0],
                        target_lon=self.KEY_LOCATIONS["ayt"][1],
                        distance_km=round(dist_to_ayt, 1),
                        urgency="medium",
                        timestamp=now,
                    )
                else:
                    return DecisionBox(
                        title="✈️ HAZIRLIK",
                        message=f"{int((soon_flights[0].terminal_exit_estimate - now).total_seconds() / 60)} dk sonra AYT İç Hatlar'da {count} yolcu çıkacak",
                        action="prepare",
                        target_lat=self.KEY_LOCATIONS["ayt"][0],
                        target_lon=self.KEY_LOCATIONS["ayt"][1],
                        urgency="medium",
                        timestamp=now,
                    )

        # 5. ÖNCELİK 5: Bir sonraki pik saat (genel)
        next_peak = peak_service.get_next_peak()
        if next_peak and user_lat and user_lon:
            peak_loc = self._match_location(next_peak.location)
            if peak_loc:
                lat, lon, _ = self.KEY_LOCATIONS[peak_loc]
                dist = self.calculate_distance(user_lat, user_lon, lat, lon)
                time_until = int((next_peak.start_time - local_now).total_seconds() / 60)
                return DecisionBox(
                    title="⏳ BEKLEME",
                    message=f"{time_until} dk sonra {next_peak.location} yoğunlaşacak ({next_peak.description})",
                    action="wait",
                    target_lat=lat,
                    target_lon=lon,
                    distance_km=round(dist, 1),
                    urgency="low",
                    timestamp=now,
                )

        # 6. DEFAULT: Bekleme modu
        if user_lat and user_lon:
            nearest, dist = self.find_nearest_location(user_lat, user_lon)
            _, _, name = self.KEY_LOCATIONS[nearest]
            return DecisionBox(
                title="🟢 BEKLEME MODU",
                message=f"Yakınınızda aktif yoğunluk yok. En yakın nokta: {name} ({dist:.1f} km)",
                action="wait",
                target_lat=self.KEY_LOCATIONS[nearest][0],
                target_lon=self.KEY_LOCATIONS[nearest][1],
                distance_km=round(dist, 1),
                urgency="low",
                timestamp=now,
            )

        return DecisionBox(
            title="🟢 BEKLEME MODU",
            message="Konum izni verinize yönlendirme alsin. Şu an için aktif yoğunluk tespit edilmedi.",
            action="wait",
            urgency="low",
            timestamp=now,
        )

    def _match_location(self, location_str: str) -> Optional[str]:
        """Lokasyon string'ini KEY_LOCATIONS anahtarıyla eşleştir"""
        location_lower = location_str.lower()

        mappings = {
            "havalimanı": "ayt", "ayt": "ayt",
            "markantalya": "markantalya", "mark": "markantalya",
            "terracity": "terracity", "terra": "terracity",
            "mall": "mallofantalya", "mall of antalya": "mallofantalya",
            "üniversite": "akdeniz_uni", "akdeniz": "akdeniz_uni", "konyaaltı üni": "akdeniz_uni",
            "hastane": "hospital", "eğitim araştırma": "hospital",
            "kaleiçi": "kaleici", "kaleici": "kaleici",
            "lara": "lara_beach", "lara sahil": "lara_beach",
            "konyaaltı": "konyaalti_beach", "konyaalti": "konyaalti_beach",
            "cam piramit": "cam_piramit", "kongre": "cam_piramit",
            "antalya spor": "antalya_spor", "spor salonu": "antalya_spor",
            "corendon": "corendon_park", "corendon park": "corendon_park",
            "merkez": "markantalya", "ana yollar": "markantalya",
        }

        for keyword, key in mappings.items():
            if keyword in location_lower:
                return key
        return None


decision_engine = DecisionEngine()