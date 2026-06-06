"""Air-quality tool. Faithful to LLEO's AirQualityProcessor: Sentinel-5P TROPOMI
collections per pollutant, mean composite, reduceRegion @5500 m, scaled values."""
from __future__ import annotations
from core.config import CONFIG
from core.earth_engine import ensure_ee
from core.geocoding import geocode
from core import outputs, visualization as viz

POLLUTANTS = {
    "NO2": {"collection": "COPERNICUS/S5P/OFFL/L3_NO2",
            "band": "tropospheric_NO2_column_number_density", "unit": "µmol/m²", "scale": 1e6},
    "SO2": {"collection": "COPERNICUS/S5P/OFFL/L3_SO2",
            "band": "SO2_column_number_density", "unit": "µmol/m²", "scale": 1e6},
    "CO":  {"collection": "COPERNICUS/S5P/OFFL/L3_CO",
            "band": "CO_column_number_density", "unit": "0.1 mmol/m²", "scale": 1e4},
    "O3":  {"collection": "COPERNICUS/S5P/OFFL/L3_O3",
            "band": "O3_column_number_density", "unit": "mmol/m²", "scale": 1e3},
    "CH4": {"collection": "COPERNICUS/S5P/OFFL/L3_CH4",
            "band": "CH4_column_volume_mixing_ratio_dry_air", "unit": "ppb", "scale": 1},
}
MAX_IMAGES = 36


def run(location: str, start_date: str, end_date: str, pollutants=None,
        lat: float = None, lon: float = None, buffer_m: int = None) -> dict:
    ensure_ee()
    import ee
    buffer_m = buffer_m or max(CONFIG.default_buffer_m, 10000)
    geo = {"name": location, "lat": lat, "lon": lon}
    if lat is None or lon is None:
        geo = geocode(location)
    region = ee.Geometry.Point([geo["lon"], geo["lat"]]).buffer(buffer_m).bounds()

    keys = [p.upper() for p in (pollutants or list(POLLUTANTS))] if pollutants else list(POLLUTANTS)
    keys = [k for k in keys if k in POLLUTANTS] or list(POLLUTANTS)

    results, first_img = {}, None
    for k in keys:
        c = POLLUTANTS[k]
        base = (ee.ImageCollection(c["collection"]).filterBounds(region)
                .filterDate(start_date, end_date).select(c["band"]))
        total = base.size().getInfo()
        if total == 0:
            results[k] = {"value": None, "unit": c["unit"]}
            continue
        coll = base if total <= MAX_IMAGES else base.sort("system:time_start").limit(MAX_IMAGES)
        mean_img = coll.mean().clip(region)
        if first_img is None:
            first_img = (k, mean_img, c)
        val = mean_img.reduceRegion(ee.Reducer.mean(), region, 5500, maxPixels=1e9) \
                      .get(c["band"]).getInfo()
        results[k] = {"value": (val * c["scale"]) if val is not None else None,
                      "unit": c["unit"], "scenes": total}

    sid = outputs.new_session_id("air")
    files = {}
    labels = [k for k in keys if results[k]["value"] is not None]
    values = [round(results[k]["value"], 3) for k in labels]
    if labels:
        files["chart"] = viz.bar_chart(labels, values,
            f"Mean pollutant levels — {geo['name']}", "concentration (scaled)",
            outputs.path_for(sid, "chart.png"), colors=["#D85A30"] * len(labels))
    if first_img is not None:
        k, img, c = first_img
        vis = {"min": 0, "max": 0.0002, "palette": ["black", "blue", "purple", "cyan",
               "green", "yellow", "red"]}
        files["map"] = viz.ee_map((geo["lat"], geo["lon"]),
            [(img, vis, f"{k} mean")], outputs.path_for(sid, "map.html"), zoom=9)

    parts = [f"{k}={results[k]['value']:.2f}{results[k]['unit']}"
             for k in labels] or ["no data"]
    summary = f"Air quality for {geo['name']} ({start_date}..{end_date}): " + ", ".join(parts)
    return {"status": "completed", "tool": "lleo_air_quality", "session_id": sid,
            "location": geo, "summary": summary, "data": results, "files": files}
