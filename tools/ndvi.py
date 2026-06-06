"""NDVI / vegetation-change tool. Faithful to LLEO's VegetationIndexProcessor:
S2_SR_HARMONIZED, QA60 cloud mask, NDVI=(B8-B4)/(B8+B4), median composite."""
from __future__ import annotations
from core.config import CONFIG
from core.earth_engine import ensure_ee
from core.geocoding import geocode
from core import outputs, visualization as viz


def _mask_qa60(img):
    qa = img.select("QA60")
    cloud = 1 << 10
    cirrus = 1 << 11
    mask = qa.bitwiseAnd(cloud).eq(0).And(qa.bitwiseAnd(cirrus).eq(0))
    return img.updateMask(mask)


def _composite(ee, region, start, end):
    coll = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(region).filterDate(start, end)
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", CONFIG.cloud_cover_threshold))
            .map(_mask_qa60))
    n = coll.size().getInfo()
    if n == 0:
        raise RuntimeError(f"No clear Sentinel-2 scenes for {start}..{end}")
    return coll.median().clip(region), n


def _ndvi(img):
    return img.normalizedDifference(["B8", "B4"]).rename("NDVI")


def run(location: str, start_year: int, end_year: int,
        lat: float = None, lon: float = None, buffer_m: int = None) -> dict:
    ensure_ee()
    import ee
    buffer_m = buffer_m or CONFIG.default_buffer_m
    geo = {"name": location, "lat": lat, "lon": lon}
    if lat is None or lon is None:
        geo = geocode(location)
    if start_year == end_year:          # single year -> compare year-1 vs year
        start_year = start_year - 1

    region = ee.Geometry.Point([geo["lon"], geo["lat"]]).buffer(buffer_m).bounds()
    start_c, n0 = _composite(ee, region, f"{start_year}-01-01", f"{start_year}-12-31")
    end_c, n1 = _composite(ee, region, f"{end_year}-01-01", f"{end_year}-12-31")
    ndvi0, ndvi1 = _ndvi(start_c), _ndvi(end_c)
    diff = ndvi1.subtract(ndvi0).rename("NDVI_change")

    def _mean(img):
        return img.reduceRegion(ee.Reducer.mean(), region, 100, maxPixels=1e9) \
                  .get(img.bandNames().get(0)).getInfo()
    m0, m1 = _mean(ndvi0), _mean(ndvi1)

    sid = outputs.new_session_id("ndvi")
    nd_vis = {"min": -0.2, "max": 0.8, "palette": ["#d7191c", "#ffffbf", "#1a9641"]}
    diff_vis = {"min": -0.4, "max": 0.4, "palette": ["#d7191c", "#ffffbf", "#1a9641"]}
    files = {}
    files["map"] = viz.ee_map((geo["lat"], geo["lon"]), [
        (ndvi0, nd_vis, f"NDVI {start_year}"),
        (ndvi1, nd_vis, f"NDVI {end_year}"),
        (diff, diff_vis, f"Change {start_year}->{end_year}"),
    ], outputs.path_for(sid, "map.html"))
    files["chart"] = viz.bar_chart(
        [str(start_year), str(end_year)], [round(m0, 3), round(m1, 3)],
        f"Mean NDVI — {geo['name']}", "NDVI", outputs.path_for(sid, "chart.png"),
        colors=["#97C459", "#1D9E75"])

    trend = "greening" if (m1 - m0) > 0.02 else "browning" if (m1 - m0) < -0.02 else "stable"
    summary = (f"NDVI for {geo['name']}: {m0:.3f} ({start_year}) -> {m1:.3f} ({end_year}), "
               f"change {m1 - m0:+.3f} ({trend}). Scenes: {n0}/{n1}.")
    return {"status": "completed", "tool": "lleo_ndvi", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"mean_start": m0, "mean_end": m1, "change": m1 - m0,
                     "start_year": start_year, "end_year": end_year,
                     "scenes": [n0, n1], "trend": trend},
            "files": files}
