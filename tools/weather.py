"""Weather tool — a direct OpenWeather query (no Earth Engine), faithful to
LLEO's WeatherForecastProcessor: /weather + /forecast, metric units."""
from __future__ import annotations
import urllib.parse
import urllib.request
import json
from core.config import CONFIG
from core.geocoding import geocode
from core import outputs, visualization as viz

BASE = "https://api.openweathermap.org/data/2.5"


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def run(location: str, lat: float = None, lon: float = None) -> dict:
    if not CONFIG.openweather_api_key:
        return {"status": "failed", "tool": "lleo_weather",
                "summary": "OPENWEATHER_API_KEY is not set in .env — cannot fetch weather."}
    geo = {"name": location, "lat": lat, "lon": lon}
    if lat is None or lon is None:
        geo = geocode(location)
    key = CONFIG.openweather_api_key
    q = urllib.parse.urlencode({"lat": geo["lat"], "lon": geo["lon"],
                                "appid": key, "units": "metric"})
    cur = _get(f"{BASE}/weather?{q}")
    fc = _get(f"{BASE}/forecast?{q}")

    times = [e["dt_txt"][5:16] for e in fc.get("list", [])][:16]
    temps = [e["main"]["temp"] for e in fc.get("list", [])][:16]
    sid = outputs.new_session_id("weather")
    files = {}
    if times:
        files["chart"] = viz.line_chart(times, [("temp °C", temps)],
            f"5-day forecast — {cur.get('name', geo['name'])}", "°C",
            outputs.path_for(sid, "chart.png"))

    c = cur.get("main", {})
    w = (cur.get("weather") or [{}])[0]
    summary = (f"{cur.get('name', geo['name'])}: {c.get('temp')}°C "
               f"(feels {c.get('feels_like')}°C), {w.get('description', '')}, "
               f"humidity {c.get('humidity')}%, wind {cur.get('wind', {}).get('speed')} m/s.")
    return {"status": "completed", "tool": "lleo_weather", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"current": c, "conditions": w.get("description"),
                     "forecast_times": times, "forecast_temps": temps},
            "files": files}
