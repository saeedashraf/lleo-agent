"""NDVI / vegetation-change tool. Faithful to LLEO's VegetationIndexProcessor:
S2_SR_HARMONIZED, QA60 cloud mask, NDVI=(B8-B4)/(B8+B4), median composite.
Adds the original 4-class vegetation classification + per-class area statistics
and the rich map (legends + boundary) and 4-panel dashboard."""
from __future__ import annotations
from core.config import CONFIG
from core.earth_engine import ensure_ee
from core.geocoding import geocode
from core import outputs, visualization as viz

# Vis config (palettes/legends) ported from vegetation_visualization.py
NDVI_VIS = {"min": -0.2, "max": 1.0,
            "palette": ["#8B0000", "#FF4500", "#FFD700", "#ADFF2F", "#228B22", "#006400"],
            "label": "NDVI", "unit": "index"}
NDVI_DIFF_VIS = {"min": -0.3, "max": 0.3,
                 "palette": ["#8B0000", "#FF6347", "#FFFACD", "#90EE90", "#006400"],
                 "label": "ΔNDVI", "unit": "change"}
# 4-class vegetation scheme: bare/water, sparse, moderate, dense
CLASS_LABELS = ["Bare/Water (<0.2)", "Sparse (0.2-0.4)", "Moderate (0.4-0.6)", "Dense (>0.6)"]
CLASS_COLORS = ["#8B4513", "#FFD700", "#ADFF2F", "#006400"]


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


def _classify(ee, ndvi):
    """1=bare/water, 2=sparse, 3=moderate, 4=dense."""
    return (ee.Image(1)
            .where(ndvi.gte(0.2), 2)
            .where(ndvi.gte(0.4), 3)
            .where(ndvi.gte(0.6), 4)
            .rename("NDVI_Class"))


def _class_pct(ee, classified, region):
    """Percent area per class (1..4) via a frequency histogram at 500 m."""
    hist = (classified.reduceRegion(ee.Reducer.frequencyHistogram(), region, 500,
                                    maxPixels=1e9).get("NDVI_Class").getInfo()) or {}
    total = sum(hist.values()) or 1
    return [100.0 * hist.get(str(i + 1), 0) / total for i in range(4)]


def _charts(geo, start_year, end_year, start_pct, end_pct, m0, m1, save_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(15, 10))
    fig.suptitle(f"Vegetation Index Analysis: {geo['name']} ({start_year} vs {end_year})",
                 fontsize=16, fontweight="bold")

    # Pie charts use only non-zero slices so labels stay readable.
    def _pie(ax, pct, year):
        idx = [i for i, v in enumerate(pct) if v > 0]
        ax.pie([pct[i] for i in idx], labels=[CLASS_LABELS[i].split(" (")[0] for i in idx],
               autopct="%1.1f%%", startangle=90, colors=[CLASS_COLORS[i] for i in idx])
        ax.set_title(f"Vegetation Distribution {year}", fontsize=12, fontweight="bold")
    _pie(ax1, start_pct, start_year)
    _pie(ax2, end_pct, end_year)

    short = [l.split(" (")[0] for l in CLASS_LABELS]
    x = np.arange(len(short)); w = 0.35
    ax3.bar(x - w / 2, start_pct, w, label=str(start_year), color=CLASS_COLORS, alpha=0.7)
    ax3.bar(x + w / 2, end_pct, w, label=str(end_year), color=CLASS_COLORS)
    ax3.set_ylabel("Percentage (%)", fontweight="bold")
    ax3.set_title("Category Comparison", fontsize=12, fontweight="bold")
    ax3.set_xticks(x); ax3.set_xticklabels(short, rotation=45, ha="right")
    ax3.legend(); ax3.grid(True, alpha=0.3)

    change = [e - s for s, e in zip(start_pct, end_pct)]
    ax4.bar(short, change, color=CLASS_COLORS)
    ax4.axhline(0, color="black", linewidth=0.8)
    ax4.set_ylabel("Change in Area (%)", fontweight="bold")
    ax4.set_title(f"Category Changes ({start_year} to {end_year})", fontsize=12, fontweight="bold")
    ax4.tick_params(axis="x", rotation=45)
    ax4.grid(True, alpha=0.3)
    for i, v in enumerate(change):
        ax4.text(i, v + (0.5 if v > 0 else -1.0), f"{v:+.1f}%", ha="center",
                 va="bottom" if v > 0 else "top", fontsize=9, fontweight="bold")

    fig.tight_layout()
    return viz.save_fig_with_preview(fig, save_path)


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
    start_pct = _class_pct(ee, _classify(ee, ndvi0), region)
    end_pct = _class_pct(ee, _classify(ee, ndvi1), region)

    sid = outputs.new_session_id("ndvi")
    b = viz.bounds_from_point(geo["lat"], geo["lon"], buffer_m)
    nd_vis = {"min": NDVI_VIS["min"], "max": NDVI_VIS["max"], "palette": NDVI_VIS["palette"]}
    diff_vis = {"min": NDVI_DIFF_VIS["min"], "max": NDVI_DIFF_VIS["max"],
                "palette": NDVI_DIFF_VIS["palette"]}
    files = {}
    files["map"] = viz.thematic_map(
        b["center"], b["southwest"], b["northeast"], [
            {"image": ndvi0, "vis": nd_vis, "name": f"NDVI {start_year}", "legend_vis": NDVI_VIS},
            {"image": ndvi1, "vis": nd_vis, "name": f"NDVI {end_year}"},
            {"image": diff, "vis": diff_vis, "name": f"Change {start_year}->{end_year}",
             "legend_vis": NDVI_DIFF_VIS},
        ], outputs.path_for(sid, "map.html"),
        marker_popup=f"<b>Vegetation Analysis</b><br>{geo['name']}<br>{start_year}-{end_year}",
        marker_color="green")
    chart, preview = _charts(geo, start_year, end_year, start_pct, end_pct, m0, m1,
                             outputs.path_for(sid, "chart.png"))
    files["chart"] = chart
    files["preview"] = preview

    trend = "greening" if (m1 - m0) > 0.02 else "browning" if (m1 - m0) < -0.02 else "stable"
    dense_change = end_pct[3] - start_pct[3]
    summary = (f"NDVI for {geo['name']}: {m0:.3f} ({start_year}) -> {m1:.3f} ({end_year}), "
               f"change {m1 - m0:+.3f} ({trend}). Dense vegetation "
               f"{start_pct[3]:.1f}%->{end_pct[3]:.1f}% ({dense_change:+.1f}%). Scenes: {n0}/{n1}.")
    return {"status": "completed", "tool": "lleo_ndvi", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"mean_start": m0, "mean_end": m1, "change": m1 - m0,
                     "start_year": start_year, "end_year": end_year,
                     "scenes": [n0, n1], "trend": trend,
                     "classes": CLASS_LABELS,
                     "class_pct_start": [round(p, 2) for p in start_pct],
                     "class_pct_end": [round(p, 2) for p in end_pct]},
            "files": files}
