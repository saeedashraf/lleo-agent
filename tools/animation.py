"""Timelapse tool — faithful to LLEO's VideoAnimationProcessor:
S2_SR_HARMONIZED monthly-median composites, SCL cloud/shadow/cirrus mask,
per-frame getThumbURL, parallel download, local PIL GIF stitching.
Bbox half-size clamped to 25 km (50x50 km max)."""
from __future__ import annotations
import io
import math
import calendar
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from core.config import CONFIG
from core.earth_engine import ensure_ee
from core.geocoding import geocode
from core import outputs

MIN_HALF, MAX_HALF = 500, 25_000
S2 = "COPERNICUS/S2_SR_HARMONIZED"
VIS_BANDS, VIS_MIN, VIS_MAX = ["B4", "B3", "B2"], 0, 3000
PARALLEL = 8


def _bbox(lat, lon, half):
    R = 6_378_137
    dlat = math.degrees(half / R)
    dlon = math.degrees(half / (R * math.cos(math.radians(lat))))
    return [lon - dlon, lat - dlat, lon + dlon, lat + dlat]


def _mask_scl(img):
    scl = img.select("SCL")
    return img.updateMask(scl.neq(3).And(scl.neq(8)).And(scl.neq(9)).And(scl.neq(10)))


def _months(sy, sm, ey, em):
    out, y, m = [], sy, sm
    while (y, m) <= (ey, em):
        out.append((y, m))
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return out


def run(location: str, start_year: int, end_year: int,
        start_month: int = 1, end_month: int = 12, fps: int = 3,
        dimension: int = 1024, half_size_m: int = MAX_HALF,
        lat: float = None, lon: float = None) -> dict:
    ensure_ee()
    import ee
    from PIL import Image

    geo = {"name": location, "lat": lat, "lon": lon}
    if lat is None or lon is None:
        geo = geocode(location)
    half = max(MIN_HALF, min(MAX_HALF, int(half_size_m)))
    region = ee.Geometry.Rectangle(_bbox(geo["lat"], geo["lon"], half))

    specs = []
    for (y, mo) in _months(start_year, start_month, end_year, end_month):
        p_start = f"{y}-{mo:02d}-01"
        last = calendar.monthrange(y, mo)[1]
        p_end = f"{y}-{mo:02d}-{last:02d}"
        monthly = (ee.ImageCollection(S2).filterBounds(region)
                   .filterDate(p_start, p_end)
                   .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 60))
                   .map(_mask_scl))
        composite = ee.Image(0).blend(monthly.median())
        rgb = composite.visualize(bands=VIS_BANDS, min=VIS_MIN, max=VIS_MAX)
        specs.append({"label": f"{calendar.month_abbr[mo]} {y}", "image": rgb,
                      "count": monthly.size()})

    counts = ee.List([s["count"] for s in specs]).getInfo()

    def _fetch(i_spec):
        i, spec = i_spec
        url = spec["image"].clip(region).getThumbURL(
            {"dimensions": dimension, "region": region, "format": "png"})
        with urllib.request.urlopen(url, timeout=120) as r:
            return i, Image.open(io.BytesIO(r.read())).convert("RGB")

    frames = [None] * len(specs)
    with ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        for i, im in ex.map(_fetch, list(enumerate(specs))):
            frames[i] = im

    sid = outputs.new_session_id("animation")
    gif_path = outputs.path_for(sid, "animation.gif")
    if frames:
        frames[0].save(gif_path, save_all=True, append_images=frames[1:],
                       duration=int(1000 / max(fps, 1)), loop=0)
        frames[0].save(outputs.path_for(sid, "preview.png"))

    summary = (f"Timelapse of {geo['name']}: {len(frames)} monthly frames "
               f"{start_month}/{start_year}->{end_month}/{end_year}, "
               f"Sentinel-2 median, {sum(counts)} scenes composited.")
    return {"status": "completed", "tool": "lleo_animation", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"frames": len(frames), "scenes_per_month": counts,
                     "labels": [s["label"] for s in specs], "fps": fps},
            "files": {"animation": gif_path,
                      "preview": outputs.path_for(sid, "preview.png")}}
