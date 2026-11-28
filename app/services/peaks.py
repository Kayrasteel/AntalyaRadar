from datetime import datetime, timedelta, time
from typing import List, Dict, Optional
import json
import os
import logging
import uuid

from app.config import get_settings
from app.models.schemas import PeakEvent, PeakPeriod

logger = logging.getLogger(__name__)
settings = get_settings()


class PeakService:
    def __init__(self):
        self.events_file = "data/events.json"
        self._ensure_data_dir()
        self.manual_events: List[PeakEvent] = []
        self._load_manual_events()

    def _ensure_data_dir(self):
        os.makedirs(os.path.dirname(self.events_file), exist_ok=True)

    def _load_manual_events(self):
        """Kaydedilmiş manuel etkinlikleri yükle"""
        try:
            if os.path.exists(self.events_file):
                with open(self.events_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.manual_events = [PeakEvent(**e) for e in data]
        except Exception as e:
            logger.error(f"Etkinlik yükleme hatası: {e}")
            self.manual_events = []

    def _save_manual_events(self):
        """Manuel etkinlikleri kaydet"""
        try:
            with open(self.events_file, "w", encoding="utf-8") as f:
                json.dump([e.model_dump(mode="json") for e in self.manual_events], f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Etkinlik kaydetme hatası: {e}")

    def get_auto_peak_periods(self) -> List[PeakPeriod]:
        """Otomatik pik saat dönemlerini hesapla"""
        now = datetime.now()
        today = now.date()
        weekday = today.weekday()  # 0=Pazartesi, 6=Pazar
        is_weekend = weekday >= 5

        periods = []

        # 1. Akdeniz Üniversitesi çıkışları
        # Hafta içi: 12:00 (öğleden sonra), 17:00 (akşam), 20:00 (gece dersleri)
        # Hafta sonu: Sadece sınav dönemlerinde
        if not is_weekend:
            uni_times = [
                (time(12, 0), time(13, 0), "Akdeniz Üniversitesi Öğle Çıkışı"),
                (time(17, 0), time(18, 0), "Akdeniz Üniversitesi Akşam Çıkışı"),
                (time(20, 0), time(21, 0), "Akdeniz Üniversitesi Gece Dersi Çıkışı"),
            ]
            for start_t, end_t, desc in uni_times:
                start_dt = datetime.combine(today, start_t)
                end_dt = datetime.combine(today, end_t)
                if end_dt > now:
                    periods.append(PeakPeriod(
                        name="Üniversite Çıkışı",
                        location="Akdeniz Üniversitesi (Konyaaltı)",
                        start_time=start_dt,
                        end_time=end_dt,
                        intensity="high" if start_t.hour == 17 else "medium",
                        description=desc,
                        countdown_seconds=int((start_dt - now).total_seconds()) if start_dt > now else 0,
                    ))

        # 2. AVM Kapanış Çıkışları
        # MarkAntalya, TerraCity, Mall of Antalya - 22:00 kapanış, 21:30-22:30 yoğun
        avm_closing = time(22, 0)
        avm_start = datetime.combine(today, time(21, 30))
        avm_end = datetime.combine(today, time(22, 30))
        if avm_end > now:
            periods.append(PeakPeriod(
                name="AVM Kapanış Yoğunluğu",
                location="MarkAntalya / TerraCity / Mall of Antalya",
                start_time=avm_start,
                end_time=avm_end,
                intensity="high",
                description="AVM kapanış saatinde çıkış yoğunluğu (21:30-22:30)",
                countdown_seconds=int((avm_start - now).total_seconds()) if avm_start > now else 0,
            ))

        # 3. Antalya Eğitim ve Araştırma Hastanesi
        # Poliklinik kapanışı 16:00, yoğunluk 15:30-17:00
        hospital_start = datetime.combine(today, time(15, 30))
        hospital_end = datetime.combine(today, time(17, 0))
        if hospital_end > now:
            periods.append(PeakPeriod(
                name="Hastane Poliklinik Çıkışı",
                location="Antalya Eğitim ve Araştırma Hastanesi (Kepez)",
                start_time=hospital_start,
                end_time=hospital_end,
                intensity="medium",
                description="Poliklinik kapanış saatinde hasta/yanında çıkışı",
                countdown_seconds=int((hospital_start - now).total_seconds()) if hospital_start > now else 0,
            ))

        # 4. Kaleiçi / Lara Gece Yaşam
        # Cuma/Cumartesi: 00:00-03:00 mekan kapanışları
        if is_weekend or weekday == 4:  # Cuma, Cumartesi, Pazar
            nightlife_start = datetime.combine(today, time(0, 0))
            nightlife_end = datetime.combine(today, time(3, 0))
            # Eğer gece yarısı geçtiyse yarın için ayarla
            if nightlife_end < now:
                nightlife_start += timedelta(days=1)
                nightlife_end += timedelta(days=1)
            periods.append(PeakPeriod(
                name="Gece Yaşam Kapanışı",
                location="Kaleiçi / Lara Bar Sokakları",
                start_time=nightlife_start,
                end_time=nightlife_end,
                intensity="high",
                description="Mekan kapanış saatlerinde toplu çıkış (00:00-03:00)",
                countdown_seconds=int((nightlife_start - now).total_seconds()) if nightlife_start > now else 0,
            ))

        # 5. Sabit günlük pik saatler (İş giriş/çıkış)
        # Sabah 07:30-09:00, Akşam 17:00-19:00
        morning_start = datetime.combine(today, time(7, 30))
        morning_end = datetime.combine(today, time(9, 0))
        if morning_end > now:
            periods.append(PeakPeriod(
                name="Sabah İş Giriş Yoğunluğu",
                location="Merkez / Lara / Konyaaltı Ana Yollar",
                start_time=morning_start,
                end_time=morning_end,
                intensity="medium",
                description="İşe giriş saatlerinde ana arterlerde yoğunluk",
                countdown_seconds=int((morning_start - now).total_seconds()) if morning_start > now else 0,
            ))

        evening_start = datetime.combine(today, time(17, 0))
        evening_end = datetime.combine(today, time(19, 0))
        if evening_end > now:
            periods.append(PeakPeriod(
                name="Akşam İş Çıkış Yoğunluğu",
                location="Merkez / Lara / Konyaaltı Ana Yollar",
                start_time=evening_start,
                end_time=evening_end,
                intensity="high",
                description="İşten çıkış saatlerinde ana arterlerde yoğunluk",
                countdown_seconds=int((evening_start - now).total_seconds()) if evening_start > now else 0,
            ))

        # Zaman sırasına göre sırala
        periods.sort(key=lambda p: p.start_time)
        return periods

    def get_manual_events(self) -> List[PeakEvent]:
        """Manuel eklenen etkinlikleri getir"""
        now = datetime.now()
        # Geçmiş etkinlikleri filtrele
        return [e for e in self.manual_events if e.end_time > now]

    def add_manual_event(self, name: str, location: str, start_time: datetime, end_time: datetime,
                         lat: Optional[float] = None, lon: Optional[float] = None) -> PeakEvent:
        """Yeni manuel etkinlik ekle"""
        event = PeakEvent(
            id=str(uuid.uuid4())[:8],
            name=name,
            location=location,
            lat=lat,
            lon=lon,
            start_time=start_time,
            end_time=end_time,
            is_recurring=False,
            source="manual",
        )
        self.manual_events.append(event)
        self._save_manual_events()
        return event

    def delete_manual_event(self, event_id: str) -> bool:
        """Manuel etkinlik sil"""
        for i, e in enumerate(self.manual_events):
            if e.id == event_id:
                self.manual_events.pop(i)
                self._save_manual_events()
                return True
        return False

    def get_all_peak_periods(self) -> List[PeakPeriod]:
        """Tüm pik dönemlerini birleştir (oto + manuel)"""
        periods = self.get_auto_peak_periods()

        # Manuel etkinlikleri PeakPeriod'e çevir
        for event in self.get_manual_events():
            periods.append(PeakPeriod(
                name=event.name,
                location=event.location,
                start_time=event.start_time,
                end_time=event.end_time,
                intensity="high",
                description=f"Manuel etkinlik: {event.name}",
                countdown_seconds=int((event.start_time - datetime.now()).total_seconds()) if event.start_time > datetime.now() else 0,
            ))

        periods.sort(key=lambda p: p.start_time)
        return periods

    def get_next_peak(self) -> Optional[PeakPeriod]:
        """Bir sonraki pik dönemi"""
        periods = self.get_all_peak_periods()
        now = datetime.now()
        for p in periods:
            if p.end_time > now:
                return p
        return None


peak_service = PeakService()