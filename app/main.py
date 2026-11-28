import asyncio
import math
import os
import sqlite3
from datetime import datetime, timezone, timedelta
import httpx
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="Antalya Pro Dispatch AI Network v5.0")
app.mount("/static", StaticFiles(directory="app/static"), name="static")

TR_TZ = timezone(timedelta(hours=3))
DB_PATH = "radar_finance.db"
TOMTOM_KEY = os.getenv("TOMTOM_API_KEY", "").strip()
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()

AI_CACHE = {"ts": None, "briefing": ""}

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS trips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            amount REAL,
            zone TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS live_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT,
            report_type TEXT,
            zone_name TEXT,
            lat REAL,
            lon REAL,
            note TEXT
        )
    """)
    conn.commit()
    conn.close()

init_db()

HOTSPOTS = [
    {"id": "markantalya", "name": "MarkAntalya & Kazım Özalp", "area": "Muratpaşa Merkez", "lat": 36.8919, "lon": 30.7036, "buffer_lat": 36.8892, "buffer_lon": 30.7068, "base_score": 80},
    {"id": "terracity", "name": "TerraCity & Tekelioğlu Aksı", "area": "Muratpaşa / Lara", "lat": 36.8531, "lon": 30.7568, "buffer_lat": 36.8562, "buffer_lon": 30.7535, "base_score": 83},
    {"id": "kaleici", "name": "Kaleiçi / Üçkapılar & Işıklar", "area": "Merkez / Gece Hattı", "lat": 36.8841, "lon": 30.7086, "buffer_lat": 36.8818, "buffer_lon": 30.7115, "base_score": 79},
    {"id": "hastane", "name": "Antalya Eğitim ve Araştırma Hast.", "area": "Meltem / Defterdarlık", "lat": 36.8895, "lon": 30.6789, "buffer_lat": 36.8870, "buffer_lon": 30.6820, "base_score": 76},
    {"id": "migros5m", "name": "5M Migros & Beach Park Aksı", "area": "Konyaaltı Giriş", "lat": 36.8794, "lon": 30.6625, "buffer_lat": 36.8768, "buffer_lon": 30.6650, "base_score": 77},
    {"id": "konyaalti", "name": "Konyaaltı Kent Meydanı & Sahil", "area": "Konyaaltı", "lat": 36.8632, "lon": 30.6378, "buffer_lat": 36.8658, "buffer_lon": 30.6410, "base_score": 75},
    {"id": "mallofantalya", "name": "Mall of Antalya & Agora Çevresi", "area": "Kepez / Sinan Aksı", "lat": 36.9128, "lon": 30.7745, "buffer_lat": 36.9102, "buffer_lon": 30.7710, "base_score": 74},
    {"id": "otogar", "name": "Antalya Şehirlerarası Otogar", "area": "Kepez", "lat": 36.9242, "lon": 30.6644, "buffer_lat": 36.9210, "buffer_lon": 30.6675, "base_score": 73},
]

class TripIn(BaseModel):
    amount: float
    zone: str = "Genel"

class ReportIn(BaseModel):
    report_type: str
    zone_name: str
    lat: float
    lon: float
    note: str = ""

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)) * 1.25, 1)

async def fetch_traffic_congestion(client: httpx.AsyncClient, spot: dict) -> dict:
    if not TOMTOM_KEY:
        return {"id": spot["id"], "congestion_pct": 0, "current_speed": 0, "live": False}
    try:
        url = f"https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json?point={spot['lat']},{spot['lon']}&key={TOMTOM_KEY}"
        resp = await client.get(url)
        if resp.status_code == 200:
            flow = resp.json().get("flowSegmentData", {})
            cur = flow.get("currentSpeed", 40)
            free = max(1, flow.get("freeFlowSpeed", 40))
            congestion = max(0, min(100, int((1 - (cur / free)) * 100)))
            return {"id": spot["id"], "congestion_pct": congestion, "current_speed": cur, "live": True}
    except Exception:
        pass
    return {"id": spot["id"], "congestion_pct": 0, "current_speed": 0, "live": False}

async def fetch_single_weather(client: httpx.AsyncClient, r: dict, now_hour: int):
    try:
        u = f"https://api.open-meteo.com/v1/forecast?latitude={r['lat']}&longitude={r['lon']}&current=temperature_2m,rain&hourly=precipitation_probability&forecast_days=1"
        resp = await client.get(u)
        d = resp.json()
        temp = d.get("current", {}).get("temperature_2m", "--")
        rain_mm = d.get("current", {}).get("rain", 0) or 0
        probs = d.get("hourly", {}).get("precipitation_probability", [])
        prob = probs[now_hour] if now_hour < len(probs) else 0
        next_prob = probs[min(now_hour + 1, len(probs) - 1)] if probs else 0
        return {
            "region": r["name"],
            "temp": temp,
            "prob": max(prob, next_prob),
            "is_raining": rain_mm > 0 or max(prob, next_prob) >= 40
        }
    except Exception:
        return {"region": r["name"], "temp": "--", "prob": 0, "is_raining": False}

async def gather_live_intel():
    regions = [
        {"name": "Muratpaşa", "lat": 36.8841, "lon": 30.7056},
        {"name": "Lara", "lat": 36.8550, "lon": 30.8030},
        {"name": "Konyaaltı", "lat": 36.8606, "lon": 30.6375},
        {"name": "Kepez", "lat": 36.9242, "lon": 30.6644},
    ]
    now_hour = datetime.now(TR_TZ).hour
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            w_tasks = [fetch_single_weather(client, r, now_hour) for r in regions]
            t_tasks = [fetch_traffic_congestion(client, s) for s in HOTSPOTS]
            results = await asyncio.gather(*w_tasks, *t_tasks)
            return results[:4], {item["id"]: item for item in results[4:]}
    except Exception:
        fallback_w = [{"region": r["name"], "temp": "--", "prob": 0, "is_raining": False} for r in regions]
        return fallback_w, {}

async def get_ai_dispatch_briefing(now: datetime, top_spots: list, weather: list, active_reports: list) -> str:
    # 10 dakikada bir AI brifingini tazeler
    if AI_CACHE["ts"] and (now - AI_CACHE["ts"]).total_seconds() < 600 and AI_CACHE["briefing"]:
        return AI_CACHE["briefing"]

    days_tr = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
    day_name = days_tr[now.weekday()]
    time_str = now.strftime("%H:%M")
    top_summary = ", ".join([f"{s['name']} ({s['score']} puan, trafik %{s['congestion_pct']})" for s in top_spots[:3]])
    rain_regions = [w["region"] for w in weather if w["is_raining"]]
    rain_txt = f"Yağış riski: {', '.join(rain_regions)}" if rain_regions else "Hava açık"

    if GEMINI_KEY:
        prompt = (
            f"Sen Antalya şehir içi yolcu taşımacılığı yapan sürücülere anlık yönlendirme veren baş dispeçersin. "
            f"Şu an günlerden {day_name}, saat {time_str}. En yüksek skorlu 3 nokta: {top_summary}. "
            f"Hava durumu: {rain_txt}. Sahadan gelen canlı sürücü bildirimi sayısı: {len(active_reports)}. "
            f"Sürücülere tam şu dakika hangi bölgede, ana caddeye girmeden hangi ara sokak/tampon cepte beklemeleri gerektiğini "
            f"ve bir sonraki 1 saatte yolcu akışının nereye kayacağını 2 kısa, net, doğrudan cümleyle söyle. Başlık veya selamlama kullanma."
        )
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
                if resp.status_code == 200:
                    ans = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    AI_CACHE["ts"] = now
                    AI_CACHE["briefing"] = ans
                    return ans
        except Exception:
            pass

    # API anahtarı yoksa çalışan yerel zekâ özeti
    best = top_spots[0]
    second = top_spots[1]
    fallback = (
        f"{day_name} {time_str} itibarıyla en güçlü akış {best['name']} ({best['score']} puan) çevresinde; "
        f"ana kapı yoğunluğuna girmeden 400m tampon cepte bekle, 15 dk içinde çağrı düşmezse {second['name']} hattına kay."
    )
    AI_CACHE["ts"] = now
    AI_CACHE["briefing"] = fallback
    return fallback

@app.get("/")
async def root():
    return FileResponse("app/static/index.html")

@app.get("/manifest.json")
async def manifest():
    return JSONResponse({
        "name": "Antalya Pro Dispatch AI",
        "short_name": "AntalyaRadar",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#09090B",
        "theme_color": "#991B1B",
        "icons": [{"src": "https://cdn-icons-png.flaticon.com/512/854/854878.png", "sizes": "512x512", "type": "image/png"}]
    })

@app.get("/api/live-radar")
async def live_radar(
    lat: float = Query(36.8841),
    lon: float = Query(30.7056),
    fuel_price: float = Query(90.0),
    consumption: float = Query(8.0)
):
    now = datetime.now(TR_TZ)
    h = now.hour
    is_weekend = now.weekday() >= 5
    cutoff = (now - timedelta(minutes=25)).isoformat()

    weather, traffic_map = await gather_live_intel()
    rain_active = any(w["is_raining"] for w in weather)

    active_reports, zone_stats = [], {}
    trip_count, gross_tl, recent_trips = 0, 0.0, []
    today_str = now.strftime("%Y-%m-%d")

    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id, created_at, report_type, zone_name, lat, lon, note FROM live_reports WHERE created_at >= ? ORDER BY id DESC", (cutoff,))
        active_reports = [
            {"id": r[0], "time": r[1][11:16], "type": r[2], "zone": r[3], "lat": r[4], "lon": r[5], "note": r[6]}
            for r in c.fetchall()
        ]
        c.execute("SELECT zone, COUNT(*), COALESCE(SUM(amount), 0) FROM trips GROUP BY zone")
        zone_stats = {row[0]: (row[1], row[2]) for row in c.fetchall()}
        c.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM trips WHERE ts LIKE ?", (f"{today_str}%",))
        trip_count, gross_tl = c.fetchone()
        c.execute("SELECT id, ts, amount, zone FROM trips WHERE ts LIKE ? ORDER BY id DESC LIMIT 10", (f"{today_str}%",))
        recent_trips = [{"id": r[0], "time": r[1][11:16], "amount": r[2], "zone": r[3]} for r in c.fetchall()]
        conn.close()
    except Exception:
        init_db()

    scored_spots = []
    for spot in HOTSPOTS:
        dist_km = haversine_km(lat, lon, spot["buffer_lat"], spot["buffer_lon"])
        fuel_cost_tl = round((dist_km * consumption / 100.0) * fuel_price, 1)
        score = spot["base_score"]

        t_info = traffic_map.get(spot["id"], {"congestion_pct": 0, "live": False})
        cong = t_info["congestion_pct"]
        if t_info["live"] and cong >= 25:
            score += min(18, int(cong * 0.35))

        if spot["id"] in ("terracity", "markantalya", "mallofantalya", "migros5m") and 13 <= h <= 22:
            score += 14 if is_weekend else 9
        if spot["id"] == "kaleici" and (h >= 21 or h <= 3):
            score += 22 if is_weekend else 13
        if spot["id"] == "hastane" and 12 <= h <= 17:
            score += 13
        if spot["id"] in ("konyaalti", "migros5m") and (16 <= h <= 23):
            score += 13
        if spot["id"] == "otogar" and (h >= 22 or h <= 8):
            score += 17
        if rain_active:
            score += 18

        live_demand_hits = [rep for rep in active_reports if rep["type"] == "DEMAND" and rep["zone"] == spot["name"]]
        if live_demand_hits:
            score += min(22, len(live_demand_hits) * 14)

        if spot["name"] in zone_stats:
            cnt, total = zone_stats[spot["name"]]
            if cnt > 0:
                score += min(8, int((total / cnt) / 80))

        net_score = max(12, min(99, int(score - (dist_km * 1.3))))
        area_label = f"{spot['area']} • Trafik Sıkışıklığı: %{cong}" if t_info["live"] else spot["area"]

        scored_spots.append({
            "id": spot["id"],
            "name": spot["name"],
            "area": area_label,
            "lat": spot["lat"],
            "lon": spot["lon"],
            "buffer_lat": spot["buffer_lat"],
            "buffer_lon": spot["buffer_lon"],
            "dist_km": dist_km,
            "fuel_cost_tl": fuel_cost_tl,
            "score": net_score,
            "live_signals": len(live_demand_hits),
            "congestion_pct": cong
        })

    scored_spots.sort(key=lambda x: x["score"], reverse=True)
    best = scored_spots[0]
    second = scored_spots[1]
    ai_briefing = await get_ai_dispatch_briefing(now, scored_spots, weather, active_reports)

    return {
        "timestamp": now.strftime("%H:%M:%S"),
        "best_target": best,
        "backup_target": second,
        "ai_briefing": ai_briefing,
        "all_spots": scored_spots,
        "weather": weather,
        "active_reports": active_reports,
        "finance": {
            "trip_count": trip_count,
            "gross_tl": round(gross_tl, 1),
            "recent_trips": recent_trips
        }
    }

@app.post("/api/reports")
async def create_report(rep: ReportIn):
    now_iso = datetime.now(TR_TZ).isoformat()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT INTO live_reports (created_at, report_type, zone_name, lat, lon, note) VALUES (?, ?, ?, ?, ?, ?)",
        (now_iso, rep.report_type, rep.zone_name, rep.lat, rep.lon, rep.note)
    )
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/trips")
async def add_trip(t: TripIn):
    now_str = datetime.now(TR_TZ).strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO trips (ts, amount, zone) VALUES (?, ?, ?)", (now_str, t.amount, t.zone))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.delete("/api/trips/reset")
async def reset_trips():
    today_str = datetime.now(TR_TZ).strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM trips WHERE ts LIKE ?", (f"{today_str}%",))
    conn.commit()
    conn.close()
    return {"ok": True}
