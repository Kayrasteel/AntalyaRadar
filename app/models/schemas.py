from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from enum import Enum


class FlightStatus(str, Enum):
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    LANDED = "landed"
    CANCELLED = "cancelled"


class FlightType(str, Enum):
    DOMESTIC = "domestic"
    INTERNATIONAL = "international"


class Flight(BaseModel):
    icao24: str
    callsign: Optional[str] = None
    origin_country: str
    est_arrival_airport: Optional[str] = None
    est_arrival_time: Optional[datetime] = None
    actual_arrival_time: Optional[datetime] = None
    flight_type: FlightType = FlightType.DOMESTIC
    status: FlightStatus = FlightStatus.SCHEDULED
    terminal_exit_estimate: Optional[datetime] = None  # iniş + 20dk


class WeatherPoint(BaseModel):
    time: datetime
    precipitation_probability: int  # 0-100
    precipitation: float  # mm
    temperature: float
    weather_code: int
    is_rain: bool = False


class RegionWeather(BaseModel):
    region_name: str
    lat: float
    lon: float
    current: WeatherPoint
    forecast: List[WeatherPoint]
    rain_alert: bool = False
    rain_start_time: Optional[datetime] = None


class PeakEvent(BaseModel):
    id: str
    name: str
    location: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    start_time: datetime
    end_time: datetime
    is_recurring: bool = False
    days_of_week: List[int] = []  # 0=Pazartesi, 6=Pazar
    source: str = "manual"  # "auto" or "manual"


class PeakPeriod(BaseModel):
    name: str
    location: str
    start_time: datetime
    end_time: datetime
    intensity: str  # "low", "medium", "high"
    description: str
    countdown_seconds: int


class DecisionBox(BaseModel):
    title: str
    message: str
    action: str  # "navigate", "wait", "prepare"
    target_lat: Optional[float] = None
    target_lon: Optional[float] = None
    distance_km: Optional[float] = None
    urgency: str  # "low", "medium", "high", "critical"
    timestamp: datetime


class FlightDensityAlert(BaseModel):
    time_slot: str  # "14:00-14:30"
    flight_count: int
    is_high_demand: bool
    flights: List[Flight]


class APIResponse(BaseModel):
    success: bool
    data: Optional[dict] = None
    error: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.now)