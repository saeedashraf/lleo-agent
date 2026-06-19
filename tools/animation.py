"""Timelapse tool — faithful to LLEO's VideoAnimationProcessor:
S2_SR_HARMONIZED monthly-median composites, SCL cloud/shadow/cirrus mask,
per-frame getThumbURL, parallel download, per-frame annotation (border + lat/lon
ticks + timestamp + counter), black placeholder for empty months, local PIL GIF
stitching, and a summary.json sidecar. Bbox half-size clamped to 25 km (50x50 km max)."""
from __future__ import annotations
import io
import os
import json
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

_FONT_PATHS = {
    "bold": [r"C:\Windows\Fonts\arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/Library/Fonts/Arial Bold.ttf"],
    "regular": [r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/Library/Fonts/Arial.ttf"],
}
_FONT_CACHE = {}


def _font(weight, size):
    from PIL import ImageFont
    key = (weight, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    for path in _FONT_PATHS.get(weight, []):
        try:
            f = ImageFont.truetype(path, size)
            _FONT_CACHE[key] = f
            return f
        except OSError:
            continue
    fallback = ImageFont.load_default()
    _FONT_CACHE[key] = fallback
    return fallback


def _bbox(lat, lon, half):
    R = 6_378_137
    dlat = math.degrees(half / R)
    dlon = math.degrees(half / (R * math.cos(math.radians(lat))))
    return [lon - dlon, lat - dlat, lon + dlon, lat + dlat]


def _fmt_lon(lon):
    return f"{abs(lon):.3f}°{'E' if lon >= 0 else 'W'}"


def _fmt_lat(lat):
    return f"{abs(lat):.3f}°{'N' if lat >= 0 else 'S'}"


def _annotate_frame(img, timestamp, bbox, frame_idx, total_frames, n_ticks=3):
    """Black border + lat/lon axis labels on all 4 sides, yellow timestamp (top
    right, inside), frame counter (top left, inside). Ported from LLEO."""
    from PIL import Image, ImageDraw
    west, south, east, north = bbox
    img = img.convert("RGB")
    iw, ih = img.size
    M_LEFT = max(80, ih // 13); M_RIGHT = max(80, ih // 13)
    M_TOP = max(40, ih // 24); M_BOTTOM = max(50, ih // 18)

    canvas = Image.new("RGB", (iw + M_LEFT + M_RIGHT, ih + M_TOP + M_BOTTOM), (12, 12, 12))
    canvas.paste(img, (M_LEFT, M_TOP))
    draw = ImageDraw.Draw(canvas)
    big = _font("bold", max(22, ih // 24))
    small = _font("regular", max(14, ih // 42))
    tick = _font("regular", max(12, ih // 52))

    def shadow_text(xy, text, font, fill="white"):
        draw.text((xy[0] + 1, xy[1] + 1), text, font=font, fill="black")
        draw.text(xy, text, font=font, fill=fill)

    for i in range(n_ticks):
        frac = i / (n_ticks - 1)
        lon = west + (east - west) * frac
        x = M_LEFT + int(iw * frac)
        label = _fmt_lon(lon)
        lb = draw.textbbox((0, 0), label, font=tick)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        draw.text((x - lw // 2, M_TOP + ih + 8), label, font=tick, fill="white")
        draw.text((x - lw // 2, max(2, M_TOP - lh - 8)), label, font=tick, fill="white")
        draw.line([(x, M_TOP + ih), (x, M_TOP + ih + 5)], fill="white", width=1)
        draw.line([(x, M_TOP), (x, M_TOP - 5)], fill="white", width=1)

    for i in range(n_ticks):
        frac = i / (n_ticks - 1)
        lat = north - (north - south) * frac
        y = M_TOP + int(ih * frac)
        label = _fmt_lat(lat)
        lb = draw.textbbox((0, 0), label, font=tick)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        draw.text((M_LEFT - lw - 8, y - lh // 2), label, font=tick, fill="white")
        draw.text((M_LEFT + iw + 8, y - lh // 2), label, font=tick, fill="white")
        draw.line([(M_LEFT, y), (M_LEFT - 5, y)], fill="white", width=1)
        draw.line([(M_LEFT + iw, y), (M_LEFT + iw + 5, y)], fill="white", width=1)

    bt = draw.textbbox((0, 0), timestamp, font=big)
    pad = 12
    shadow_text((M_LEFT + iw - (bt[2] - bt[0]) - pad, M_TOP + pad), timestamp, big, fill="#FFD700")
    shadow_text((M_LEFT + pad, M_TOP + pad), f"{frame_idx}/{total_frames}", small, fill="white")
    return canvas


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
        lat: float = None, lon: float = None, annotate: bool = True) -> dict:
    ensure_ee()
    import ee
    from PIL import Image

    geo = {"name": location, "lat": lat, "lon": lon}
    if lat is None or lon is None:
        geo = geocode(location)
    half = max(MIN_HALF, min(MAX_HALF, int(half_size_m)))
    dimension = max(512, min(int(dimension), 2048))
    bbox = _bbox(geo["lat"], geo["lon"], half)
    region = ee.Geometry.Rectangle(bbox)

    specs = []
    for (y, mo) in _months(start_year, start_month, end_year, end_month):
        last = calendar.monthrange(y, mo)[1]
        monthly = (ee.ImageCollection(S2).filterBounds(region)
                   .filterDate(f"{y}-{mo:02d}-01", f"{y}-{mo:02d}-{last:02d}")
                   .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 60))
                   .map(_mask_scl))
        composite = ee.Image(0).blend(monthly.median())
        rgb = composite.visualize(bands=VIS_BANDS, min=VIS_MIN, max=VIS_MAX)
        specs.append({"label": f"{calendar.month_abbr[mo]} {y}", "image": rgb,
                      "count": monthly.size()})

    counts = ee.List([s["count"] for s in specs]).getInfo()
    total = len(specs)

    def _fetch(i_spec):
        i, spec = i_spec
        if counts[i] == 0:                       # no scenes -> black placeholder
            return i, Image.new("RGB", (dimension, dimension), (0, 0, 0))
        url = spec["image"].clip(region).getThumbURL(
            {"dimensions": dimension, "region": region, "format": "png"})
        with urllib.request.urlopen(url, timeout=120) as r:
            return i, Image.open(io.BytesIO(r.read())).convert("RGB")

    frames = [None] * total
    with ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        for i, im in ex.map(_fetch, list(enumerate(specs))):
            if annotate:
                im = _annotate_frame(im, specs[i]["label"], bbox, i + 1, total)
            frames[i] = im

    sid = outputs.new_session_id("animation")
    gif_path = outputs.path_for(sid, "animation.gif")
    preview_path = outputs.path_for(sid, "preview.png")
    if frames:
        frames[0].save(gif_path, save_all=True, append_images=frames[1:],
                       duration=int(1000 / max(fps, 1)), loop=0)
        frames[0].save(preview_path)

    per_frame = [{"frame": i + 1, "label": specs[i]["label"], "scenes": counts[i],
                  "had_data": counts[i] > 0} for i in range(total)]
    summary_path = outputs.path_for(sid, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({"location": geo, "frames": total, "fps": fps,
                   "area_km2": round((2 * half / 1000) ** 2, 1),
                   "dimension": dimension, "bbox": bbox,
                   "scenes_total": sum(counts), "per_frame": per_frame}, f, indent=2)

    empty = sum(1 for c in counts if c == 0)
    summary = (f"Timelapse of {geo['name']}: {total} monthly frames "
               f"{start_month}/{start_year}->{end_month}/{end_year}, "
               f"Sentinel-2 median, {sum(counts)} scenes composited"
               + (f" ({empty} month(s) had no clear scenes — shown black)." if empty else "."))
    return {"status": "completed", "tool": "lleo_animation", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"frames": total, "scenes_per_month": counts,
                     "empty_months": empty, "labels": [s["label"] for s in specs],
                     "fps": fps, "area_km2": round((2 * half / 1000) ** 2, 1)},
            "files": {"animation": gif_path, "preview": preview_path, "summary": summary_path}}
