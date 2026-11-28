import httpx
from datetime import datetime, timedelta, timezone
from typing import List, Optional
import logging

from app.config import get_settings
from app.models.schemas import Flight, FlightType, FlightStatus, FlightDensityAlert

logger = logging.getLogger(__name__)
settings = get_settings()


class FlightService:
    def __init__(self):
        self.base_url = settings.OPENSKY_BASE_URL
        self.ayt_lat = settings.AYT_LAT
        self.ayt_lon = settings.AYT_LON
        self.radius_km = settings.AYT_RADIUS_KM
        self.lookahead_hours = settings.FLIGHT_LOOKAHEAD_HOURS
        self.buffer_minutes = settings.FLIGHT_EXIT_BUFFER_MINUTES
        self.threshold = settings.HIGH_DEMAND_THRESHOLD

    async def fetch_arrivals(self) -> List[Flight]:
        """OpenSky Network'ten AYT'ye gelen uçuşları çek"""
        try:
            # OpenSky arrival endpoint - arrivals for an airport
            # LTAI = Antalya Havalimanı ICAO kodu
            url = f"{self.base_url}/flights/arrival"
            params = {
                "airport": "LTAI",
                "begin": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
                "end": int((datetime.now(timezone.utc) + timedelta(hours=self.lookahead_hours)).timestamp()),
            }

            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                data = response.json()

            flights = []
            for item in data:
                flight = self._parse_flight(item)
                if flight:
                    flights.append(flight)

            return flights

        except Exception as e:
            logger.error(f"Uçuş verisi çekme hatası: {e}")
            return await self._get_mock_flights()

    def _parse_flight(self, item: dict) -> Optional[Flight]:
        """OpenSky verisini Flight modeline çevir"""
        try:
            # OpenSky arrival response format:
            # icao24, firstSeen, estDepartureAirport, lastSeen, estArrivalAirport, callsign, ...
            icao24 = item.get("icao24", "").strip()
            callsign = item.get("callsign", "").strip() if item.get("callsign") else None
            origin = item.get("estDepartureAirport", "").strip()
            dest = item.get("estArrivalAirport", "").strip()

            if dest != "LTAI":
                return None

            # Tahmini iniş zamanı (lastSeen veya firstSeen + süre)
            est_arrival = None
            if item.get("lastSeen"):
                est_arrival = datetime.fromtimestamp(item["lastSeen"], tz=timezone.utc)
            elif item.get("firstSeen"):
                est_arrival = datetime.fromtimestamp(item["firstSeen"], tz=timezone.utc) + timedelta(hours=1)

            if not est_arrival:
                return None

            # Sadece önümüzdeki saatlerdeki uçuşları al
            now = datetime.now(timezone.utc)
            if est_arrival < now - timedelta(minutes=30):
                return None
            if est_arrival > now + timedelta(hours=self.lookahead_hours):
                return None

            # Uçak türüne göre domestic/international tahmini
            flight_type = self._guess_flight_type(origin, callsign)

            # Terminal çıkış tahmini = iniş + 20dk
            terminal_exit = est_arrival + timedelta(minutes=self.buffer_minutes)

            return Flight(
                icao24=icao24,
                callsign=callsign,
                origin_country=origin,
                est_arrival_airport=dest,
                est_arrival_time=est_arrival,
                flight_type=flight_type,
                status=FlightStatus.SCHEDULED if est_arrival > now else FlightStatus.ACTIVE,
                terminal_exit_estimate=terminal_exit,
            )

        except Exception as e:
            logger.warning(f"Uçuş parse hatası: {e}")
            return None

    def _guess_flight_type(self, origin: str, callsign: Optional[str]) -> FlightType:
        """Kalkış havalimanına ve callsign'e göre iç/dış hat tahmini"""
        # Türkiye havalimanları ICAO kodları
        domestic_airports = {
            "LTBJ", "LTBA", "LTFJ", "LTAC", "LTAF", "LTAI", "LTAJ", "LTAK",
            "LTAL", "LTAN", "LTAQ", "LTAR", "LTAS", "LTAU", "LTAV", "LTAW",
            "LTAY", "LTAZ", "LTCA", "LTCB", "LTCC", "LTCD", "LTCE", "LTCF",
            "LTCG", "LTCH", "LTCI", "LTCJ", "LTCK", "LTCL", "LTCM", "LTCN",
            "LTCO", "LTCP", "LTCQ", "LTCR", "LTCS", "LTCT", "LTCU", "LTCV",
            "LTCW", "LTCX", "LTCY", "LTCZ",
        }

        if origin in domestic_airports:
            return FlightType.DOMESTIC

        # Callsign ile tahmin (THY, PC, TK = domestic genelde)
        if callsign:
            callsign_upper = callsign.upper()
            if callsign_upper.startswith(("THY", "TK", "PC", "AJA", "SXS")):
                # THY hem iç hem dış yapıyor, origin'e bakmak daha güvenli
                pass

        return FlightType.INTERNATIONAL

    def analyze_density(self, flights: List[Flight]) -> List[FlightDensityAlert]:
        """30 dakikalık dilimlerde uçuş yoğunluğunu analiz et"""
        if not flights:
            return []

        # Terminal çıkış zamanlarına göre grupla
        slots = {}
        for flight in flights:
            if flight.terminal_exit_estimate:
                slot_key = flight.terminal_exit_estimate.replace(
                    minute=(flight.terminal_exit_estimate.minute // 30) * 30,
                    second=0,
                    microsecond=0
                )
                slot_str = slot_key.strftime("%H:%M") + "-" + (slot_key + timedelta(minutes=30)).strftime("%H:%M")

                if slot_str not in slots:
                    slots[slot_str] = []
                slots[slot_str].append(flight)

        alerts = []
        for slot_str, slot_flights in sorted(slots.items()):
            count = len(slot_flights)
            is_high = count >= self.threshold
            alerts.append(FlightDensityAlert(
                time_slot=slot_str,
                flight_count=count,
                is_high_demand=is_high,
                flights=slot_flights
            ))

        return alerts

    async def get_flights_with_alerts(self) -> dict:
        """Uçuşları getir ve yoğunluk analizi yap"""
        flights = await self.fetch_arrivals()
        alerts = self.analyze_density(flights)

        # Sadece gelecek 2 saatin verilerini filtrele
        now = datetime.now(timezone.utc)
        cutoff = now + timedelta(hours=self.lookahead_hours)
        future_flights = [f for f in flights if f.terminal_exit_estimate and f.terminal_exit_estimate <= cutoff]

        return {
            "flights": future_flights,
            "alerts": alerts,
            "high_demand_slots": [a for a in alerts if a.is_high_demand],
            "total_flights": len(future_flights),
            "updated_at": datetime.now(timezone.utc),
        }

    async def _get_mock_flights(self) -> List[Flight]:
        """API başarısız olursa test verisi döndür"""
        now = datetime.now(timezone.utc)
        mock_flights = [
            Flight(
                icao24="4b1801",
                callsign="THY123",
                origin_country="Turkey",
                est_arrival_airport="LTAI",
                est_arrival_time=now + timedelta(minutes=45),
                flight_type=FlightType.DOMESTIC,
                terminal_exit_estimate=now + timedelta(minutes=65),
            ),
            Flight(
                icao24="4b1802",
                callsign="PC456",
                origin_country="Turkey",
                est_arrival_airport="LTAI",
                est_arrival_time=now + timedelta(minutes=50),
                flight_type=FlightType.DOMESTIC,
                terminal_exit_estimate=now + timedelta(minutes=70),
            ),
            Flight(
                icao24="4b1803",
                callsign="TK789",
                origin_country="Turkey",
                est_arrival_airport="LTAI",
                est_arrival_time=now + timedelta(minutes=55),
                flight_type=FlightType.DOMESTIC,
                terminal_exit_estimate=now + timedelta(minutes=75),
            ),
            Flight(
                icao24="abc123",
                callsign="DL123",
                origin_country="United States",
                est_arrival_airport="LTAI",
                est_arrival_time=now + timedelta(minutes=70),
                flight_type=FlightType.INTERNATIONAL,
                terminal_exit_estimate=now + timedelta(minutes=90),
            ),
        ]
        return mock_flights


flight_service = FlightService()