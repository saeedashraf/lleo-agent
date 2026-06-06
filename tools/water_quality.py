"""Water-quality tool. Faithful to LLEO's WaterQualityProcessor: Sentinel-2
indices NDWI(B3,B8), Turbidity NDTI(B4,B3), Chlorophyll NDCI(B5,B4),
TSM=B5/10000, CDOM=B3/B2."""
from __future__ import annotations
from core.config import CONFIG
from core.earth_engine import ensure_ee
from core.geocoding import geocode
from core import outputs, visualization as viz

INDICATORS = ["NDWI", "Turbidity", "Chlorophyll", "TSM", "CDOM"]


def _add_indices(img):
    ndwi = img.normalizedDifference(["B3", "B8"]).rename("NDWI")
    turb = img.normalizedDifference(["B4", "B3"]).rename("Turbidity")
    chl = img.normalizedDifference(["B5", "B4"]).rename("Chlorophyll")
    tsm = img.select("B5").divide(10000).rename("TSM")
    cdom = img.select("B3").divide(img.select("B2")).rename("CDOM")
    return img.addBands([ndwi, turb, chl, tsm, cdom])


def run(location: str, start_year: int, end_year: int, indicators=None,
        lat: float = None, lon: float = None, buffer_m: int = None) -> dict:
    ensure_ee()
    import ee
    buffer_m = buffer_m or CONFIG.default_buffer_m
    geo = {"name": location, "lat": lat, "lon": lon}
    if lat is None or lon is None:
        geo = geocode(location)
    region = ee.Geometry.Point([geo["lon"], geo["lat"]]).buffer(buffer_m).bounds()

    coll = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(region).filterDate(f"{start_year}-01-01", f"{end_year}-12-31")
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", CONFIG.cloud_cover_threshold))
            .map(_add_indices))
    n = coll.size().getInfo()
    if n == 0:
        raise RuntimeError("No clear Sentinel-2 scenes for the requested water analysis.")

    wanted = [i for i in (indicators or INDICATORS) if i in INDICATORS] or INDICATORS
    means = {}
    for ind in wanted:
        img = coll.select(ind).mean().clip(region)
        means[ind] = img.reduceRegion(ee.Reducer.mean(), region, 500, maxPixels=1e9) \
                        .get(ind).getInfo()

    sid = outputs.new_session_id("water")
    files = {}
    labels = [k for k in wanted if means.get(k) is not None]
    values = [round(means[k], 3) for k in labels]
    if labels:
        files["chart"] = viz.bar_chart(labels, values,
            f"Water-quality indicators — {geo['name']}", "index value",
            outputs.path_for(sid, "chart.png"), colors=["#1C7293"] * len(labels))
    ndwi_img = coll.select("NDWI").mean().clip(region)
    tc = coll.select(["B4", "B3", "B2"]).mean().clip(region)
    files["map"] = viz.ee_map((geo["lat"], geo["lon"]), [
        (tc, {"min": 0, "max": 3000}, "True color"),
        (ndwi_img, {"min": -0.3, "max": 0.5, "palette": ["#deebf7", "#3182bd"]}, "NDWI"),
    ], outputs.path_for(sid, "map.html"))

    summary = (f"Water quality for {geo['name']} ({start_year}-{end_year}, {n} scenes): "
               + ", ".join(f"{k}={means[k]:.3f}" for k in labels))
    return {"status": "completed", "tool": "lleo_water_quality", "session_id": sid,
            "location": geo, "summary": summary, "data": means, "files": files}
