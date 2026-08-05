"""Weather tool — a direct OpenWeather query (no Earth Engine), faithful to
LLEO's WeatherForecastProcessor + visualization: /weather + /forecast, metric
units, a folium map with the 5 OpenWeatherMap tile overlays + a rich current-
conditions popup, and a 6-panel forecast dashboard (temperature, humidity,
precipitation+probability, wind+gust, conditions pie, daily summary)."""
from __future__ import annotations
import urllib.parse
import urllib.request
import json
import datetime
from core.config import CONFIG
from core.geocoding import geocode
from core import outputs, visualization as viz

BASE = "https://api.openweathermap.org/data/2.5"
_DIRS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
         "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
_COND_COLORS = {"Clear": "#FFD700", "Clouds": "#B0C4DE", "Rain": "#4682B4",
                "Snow": "#E0E8FF", "Drizzle": "#87CEEB", "Thunderstorm": "#483D8B",
                "Mist": "#D3D3D3", "Fog": "#C0C0C0", "Haze": "#DEB887"}


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def _wind_dir(deg) -> str:
    if deg is None:
        return ""
    return _DIRS[int((deg + 11.25) / 22.5) % 16]


def _local_time(ts, tz_off, fmt="%H:%M") -> str:
    if not ts:
        return ""
    return datetime.datetime.utcfromtimestamp(ts + (tz_off or 0)).strftime(fmt)


def _make_map(cur, lat, lon, name, save_path):
    import folium
    key = CONFIG.openweather_api_key
    m = folium.Map(location=[lat, lon], zoom_start=10)
    folium.TileLayer("OpenStreetMap").add_to(m)
    for layer, label in [("temp_new", "Temperature"), ("precipitation_new", "Precipitation"),
                         ("wind_new", "Wind"), ("clouds_new", "Clouds"), ("pressure_new", "Pressure")]:
        folium.TileLayer(
            tiles=f"https://tile.openweathermap.org/map/{layer}/{{z}}/{{x}}/{{y}}.png?appid={key}",
            attr="OpenWeatherMap", name=label, overlay=True, control=True, opacity=0.6).add_to(m)

    main = cur.get("main", {})
    wind = cur.get("wind", {})
    w = (cur.get("weather") or [{}])[0]
    tz = cur.get("timezone", 0)
    wind_line = f"💨 Wind: {wind.get('speed', 0)} m/s {_wind_dir(wind.get('deg'))}"
    if wind.get("gust"):
        wind_line += f" (gust {wind['gust']} m/s)"
    rain = cur.get("rain", {}); snow = cur.get("snow", {})
    precip = ""
    if rain.get("1h") or rain.get("3h"):
        precip += f"🌧️ Rain: {rain.get('1h') or rain.get('3h')} mm<br>"
    if snow.get("1h") or snow.get("3h"):
        precip += f"❄️ Snow: {snow.get('1h') or snow.get('3h')} mm<br>"
    vis_m = cur.get("visibility")
    vis_line = f"👁️ Visibility: {vis_m / 1000:.1f} km<br>" if vis_m is not None else ""
    sr = _local_time(cur.get("sys", {}).get("sunrise"), tz)
    ss = _local_time(cur.get("sys", {}).get("sunset"), tz)
    sun_line = f"🌅 {sr} &nbsp; 🌇 {ss} (local)<br>" if sr and ss else ""
    popup_html = f"""<div style="font-family:Arial,sans-serif; min-width:240px;">
    <b style="font-size:14px;">Current Weather — {name}</b><hr>
    🌡️ {main.get('temp')}°C (min {main.get('temp_min','–')} / max {main.get('temp_max','–')})<br>
    🤚 Feels Like: {main.get('feels_like')}°C<br>
    💧 Humidity: {main.get('humidity')}%<br>
    🔽 Pressure: {main.get('pressure')} hPa<br>
    {wind_line}<br>
    ☁️ Clouds: {cur.get('clouds', {}).get('all', '–')}%<br>
    {precip}{vis_line}{sun_line}
    <b>Conditions:</b> {w.get('description', '').title()}</div>"""
    folium.Marker([lat, lon], popup=folium.Popup(popup_html, max_width=350),
                  icon=folium.Icon(color="orange", icon="cloud")).add_to(m)
    folium.LayerControl().add_to(m)
    m.save(save_path)
    return save_path


def _make_charts(cur, fc, name, save_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    flist = fc.get("list", [])
    first48 = flist[:16]
    times = [f["dt_txt"].split(" ")[1][:5] for f in first48]
    x = np.arange(len(times))
    temps = [f["main"]["temp"] for f in first48]
    feels = [f["main"].get("feels_like", f["main"]["temp"]) for f in first48]
    humidity = [f["main"]["humidity"] for f in first48]
    rain = [f.get("rain", {}).get("3h", 0) for f in first48]
    snow = [f.get("snow", {}).get("3h", 0) for f in first48]
    pop = [f.get("pop", 0) * 100 for f in first48]
    wspeed = [f.get("wind", {}).get("speed", 0) for f in first48]
    wgust = [f.get("wind", {}).get("gust", 0) for f in first48]

    fig, axes = plt.subplots(3, 2, figsize=(16, 14))
    fig.suptitle(f"Weather Forecast Dashboard — {name}", fontsize=17, fontweight="bold", y=0.98)

    # 1. Temperature + feels-like
    ax = axes[0, 0]
    ax.plot(x, temps, "r-", lw=2, marker="o", ms=4, label="Temperature")
    ax.plot(x, feels, "r--", lw=1, alpha=0.6, label="Feels like")
    ax.fill_between(x, temps, alpha=0.15, color="red")
    ax.set_xticks(x); ax.set_xticklabels(times, rotation=45, fontsize=8)
    ax.set_ylabel("°C", fontweight="bold")
    ax.set_title("48-Hour Temperature Forecast", fontsize=12, fontweight="bold")
    if temps:
        ax.axhline(min(temps), color="blue", ls="--", alpha=.4, label=f"Min {min(temps):.1f}°C")
        ax.axhline(max(temps), color="red", ls="--", alpha=.4, label=f"Max {max(temps):.1f}°C")
    ax.legend(loc="upper right", fontsize=8); ax.grid(True, alpha=0.3)

    # 2. Humidity
    ax = axes[0, 1]
    ax.bar(x, humidity, color="#4682B4", alpha=0.7)
    ax.set_xticks(x); ax.set_xticklabels(times, rotation=45, fontsize=8)
    ax.set_ylabel("Humidity (%)", fontweight="bold"); ax.set_ylim(0, 100)
    ax.set_title("48-Hour Humidity Forecast", fontsize=12, fontweight="bold")
    ax.grid(True, alpha=0.3, axis="y")

    # 3. Precipitation + probability
    ax = axes[1, 0]
    ax.bar(x, [r + s for r, s in zip(rain, snow)], color="#87CEEB", alpha=0.8, label="Rain+Snow (mm)")
    if any(s > 0 for s in snow):
        ax.bar(x, snow, color="#E0E8FF", alpha=0.9, label="Snow (mm)")
    ax.set_xticks(x); ax.set_xticklabels(times, rotation=45, fontsize=8)
    ax.set_ylabel("Precip (mm / 3h)", fontweight="bold", color="#4682B4")
    ax.set_title("48-Hour Precipitation & Probability", fontsize=12, fontweight="bold")
    ax.grid(True, alpha=0.3, axis="y")
    ax2 = ax.twinx()
    ax2.plot(x, pop, "o-", color="#FF8C00", lw=1.5, ms=4, alpha=0.8, label="Prob. %")
    ax2.set_ylabel("Probability (%)", fontweight="bold", color="#FF8C00"); ax2.set_ylim(0, 105)
    ax2.tick_params(axis="y", labelcolor="#FF8C00")
    l1, lb1 = ax.get_legend_handles_labels(); l2, lb2 = ax2.get_legend_handles_labels()
    ax.legend(l1 + l2, lb1 + lb2, loc="upper right", fontsize=8)

    # 4. Wind speed + gust
    ax = axes[1, 1]
    ax.plot(x, wspeed, "g-", lw=2, marker="o", ms=4, label="Speed")
    if any(g > 0 for g in wgust):
        ax.plot(x, wgust, "g--", lw=1, alpha=0.6, marker="^", ms=3, label="Gust")
        ax.fill_between(x, wspeed, wgust, alpha=0.10, color="green")
    ax.set_xticks(x); ax.set_xticklabels(times, rotation=45, fontsize=8)
    ax.set_ylabel("m/s", fontweight="bold")
    ax.set_title("48-Hour Wind Forecast", fontsize=12, fontweight="bold")
    ax.legend(loc="upper right", fontsize=8); ax.grid(True, alpha=0.3)

    # 5. Conditions distribution pie
    ax = axes[2, 0]
    conds = {}
    for f in flist:
        c = f["weather"][0]["main"]
        conds[c] = conds.get(c, 0) + 1
    if conds:
        ax.pie(list(conds.values()), labels=list(conds.keys()), autopct="%1.0f%%",
               colors=[_COND_COLORS.get(k, "#808080") for k in conds], startangle=90,
               textprops={"fontsize": 9})
    ax.set_title("5-Day Conditions Distribution", fontsize=12, fontweight="bold")

    # 6. Daily summary (avg temp + total precip)
    ax = axes[2, 1]
    d_temps, d_precip, d_labels = [], [], []
    for i in range(0, min(40, len(flist)), 8):
        day = flist[i:i + 8]
        if not day:
            continue
        d_temps.append(float(np.mean([d["main"]["temp"] for d in day])))
        d_precip.append(sum(d.get("rain", {}).get("3h", 0) + d.get("snow", {}).get("3h", 0) for d in day))
        parts = day[0]["dt_txt"].split(" ")[0].split("-")
        d_labels.append(f"{parts[2]}/{parts[1]}" if len(parts) == 3 else f"Day {len(d_temps)}")
    dx = np.arange(len(d_labels)); width = 0.38
    if d_temps:
        tbars = ax.bar(dx - width / 2, d_temps, width, label="Avg Temp (°C)", edgecolor="black")
        for bar, t in zip(tbars, d_temps):
            bar.set_color("#4169E1" if t < 10 else "#FFA500" if t < 20 else "#FF4500")
            ax.text(bar.get_x() + bar.get_width() / 2, t + 0.3, f"{t:.1f}°", ha="center",
                    fontsize=8, fontweight="bold")
        axp = ax.twinx()
        axp.bar(dx + width / 2, d_precip, width, color="#4682B4", alpha=0.6, label="Total Precip (mm)")
        axp.set_ylabel("Precipitation (mm)", fontweight="bold", color="#4682B4")
        axp.tick_params(axis="y", labelcolor="#4682B4")
        ax.set_xticks(dx); ax.set_xticklabels(d_labels)
        ax.set_ylabel("Temperature (°C)", fontweight="bold")
        ax.grid(True, alpha=0.3, axis="y")
        h1, hl1 = ax.get_legend_handles_labels(); h2, hl2 = axp.get_legend_handles_labels()
        ax.legend(h1 + h2, hl1 + hl2, loc="upper right", fontsize=8)
    ax.set_title("5-Day Daily Summary", fontsize=12, fontweight="bold")

    fig.tight_layout(rect=[0, 0, 1, 0.96])
    return viz.save_fig_with_preview(fig, save_path)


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

    sid = outputs.new_session_id("weather")
    name = cur.get("name", geo["name"])
    files = {}
    files["map"] = _make_map(cur, geo["lat"], geo["lon"], name, outputs.path_for(sid, "map.html"))
    chart, preview = _make_charts(cur, fc, name, outputs.path_for(sid, "chart.png"))
    files["chart"] = chart
    files["preview"] = preview

    c = cur.get("main", {})
    wind = cur.get("wind", {})
    w = (cur.get("weather") or [{}])[0]
    tz = cur.get("timezone", 0)
    times = [e["dt_txt"][5:16] for e in fc.get("list", [])][:16]
    temps = [e["main"]["temp"] for e in fc.get("list", [])][:16]
    wdir = _wind_dir(wind.get("deg"))
    summary = (f"{name}: {c.get('temp')}°C (feels {c.get('feels_like')}°C), "
               f"{w.get('description', '')}, humidity {c.get('humidity')}%, "
               f"pressure {c.get('pressure')} hPa, wind {wind.get('speed')} m/s {wdir}, "
               f"clouds {cur.get('clouds', {}).get('all', '–')}%.")
    return {"status": "completed", "tool": "lleo_weather", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"current": c, "conditions": w.get("description"),
                     "wind": {"speed": wind.get("speed"), "deg": wind.get("deg"),
                              "dir": wdir, "gust": wind.get("gust")},
                     "clouds": cur.get("clouds", {}).get("all"),
                     "visibility_km": (cur.get("visibility") / 1000) if cur.get("visibility") else None,
                     "sunrise": _local_time(cur.get("sys", {}).get("sunrise"), tz),
                     "sunset": _local_time(cur.get("sys", {}).get("sunset"), tz),
                     "forecast_times": times, "forecast_temps": temps},
            "files": files}
