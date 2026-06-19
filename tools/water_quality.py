"""Water-quality tool. Faithful to LLEO's WaterQualityProcessor: Sentinel-2
indices NDWI(B3,B8), Turbidity NDTI(B4,B3), Chlorophyll NDCI(B5,B4),
TSM=B5/10000, CDOM=B3/B2. Adds the original per-index thematic maps (palettes +
legends), the WQI composite (0-100), and a 4-panel dashboard."""
from __future__ import annotations
from core.config import CONFIG
from core.earth_engine import ensure_ee
from core.geocoding import geocode
from core import outputs, visualization as viz

INDICATORS = ["NDWI", "Turbidity", "Chlorophyll", "TSM", "CDOM"]

# Vis config (palettes/legends) ported from water_quality_visualization.py
WATER_VIS = {
    "NDWI": {"min": -0.5, "max": 1.0, "palette": ["red", "yellow", "green", "cyan", "blue"],
             "label": "NDWI", "unit": "index"},
    "Turbidity": {"min": -0.5, "max": 0.5, "palette": ["blue", "green", "yellow", "orange", "red"],
                  "label": "Turbidity\n(NDTI)", "unit": "index"},
    "Chlorophyll": {"min": -0.5, "max": 0.5, "palette": ["blue", "cyan", "green", "yellow", "red"],
                    "label": "Chloro\n(NDCI)", "unit": "index"},
    "TSM": {"min": 0.0, "max": 0.06, "palette": ["#08306b", "#2171b5", "#6baed6", "#fee090", "#d73027"],
            "label": "TSM", "unit": "refl."},
    "CDOM": {"min": 0.5, "max": 3.0, "palette": ["#f7fbff", "#9ecae1", "#3182bd", "#6a3d9a", "#4a1486"],
             "label": "CDOM", "unit": "ratio"},
}
BAR_COLORS = ["#4169e1", "#8b4513", "#228b22", "#b8860b", "#6a3d9a"]


def _add_indices(img):
    ndwi = img.normalizedDifference(["B3", "B8"]).rename("NDWI")
    turb = img.normalizedDifference(["B4", "B3"]).rename("Turbidity")
    chl = img.normalizedDifference(["B5", "B4"]).rename("Chlorophyll")
    tsm = img.select("B5").divide(10000).rename("TSM")
    cdom = img.select("B3").divide(img.select("B2")).rename("CDOM")
    return img.addBands([ndwi, turb, chl, tsm, cdom])


def calculate_wqi(ndwi=0.0, turbidity=0.0, chlorophyll=0.0, tsm=0.0, cdom=0.0):
    """Water Quality Index (0-100), ported faithfully from the LLEO viz module.
    Sub-scores map each index to 0-100; weights NDWI .25, Turb .25, Chl .20,
    TSM .15, CDOM .15. Returns (wqi, sub_scores dict)."""
    ndwi = ndwi or 0.0; turbidity = turbidity or 0.0; chlorophyll = chlorophyll or 0.0
    tsm = tsm or 0.0; cdom = cdom or 0.0
    sub = {
        "NDWI": min(max((ndwi + 1) / 2 * 100, 0), 100),
        "Turbidity": min(max((1 - turbidity) / 2 * 100, 0), 100),
        "Chlorophyll": min(max((1 - abs(chlorophyll)) * 100, 0), 100),
        "TSM": min(max((1 - tsm / 0.1) * 100, 0), 100),
        "CDOM": min(max((1 - abs(cdom - 1.0) / 2.0) * 100, 0), 100),
    }
    wqi = (0.25 * sub["NDWI"] + 0.25 * sub["Turbidity"] + 0.20 * sub["Chlorophyll"]
           + 0.15 * sub["TSM"] + 0.15 * sub["CDOM"])
    return wqi, sub


def _classify_wqi(wqi):
    return ("Excellent" if wqi >= 80 else "Good" if wqi >= 60 else
            "Fair" if wqi >= 40 else "Poor" if wqi >= 20 else "Very Poor")


def _charts(geo, start_year, end_year, means, wqi, sub, save_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(15, 10))
    period = str(start_year) if start_year == end_year else f"{start_year} vs {end_year}"
    fig.suptitle(f"Water Quality Analysis: {geo['name']} ({period})",
                 fontsize=16, fontweight="bold")

    # 1. Index means
    labels = [k for k in INDICATORS if means.get(k) is not None]
    vals = [means[k] for k in labels]
    colors = [BAR_COLORS[INDICATORS.index(k)] for k in labels]
    ax1.bar(labels, vals, color=colors)
    ax1.set_ylabel("Index / Ratio Value", fontweight="bold")
    ax1.set_title("Water Quality Parameters", fontsize=12, fontweight="bold")
    ax1.grid(True, alpha=0.3)
    for i, v in enumerate(vals):
        ax1.text(i, v, f"{v:.3f}", ha="center", va="bottom", fontsize=8)

    # 2. WQI pie (quality vs deficiency)
    ax2.pie([wqi, 100 - wqi], labels=["Quality", "Deficiency"], autopct="%1.1f%%",
            colors=["#00b050", "#d9d9d9"], startangle=90)
    ax2.set_title(f"Water Quality Index: {wqi:.1f}% ({_classify_wqi(wqi)})",
                  fontsize=12, fontweight="bold")

    # 3. Per-index sub-scores that feed the WQI (all real, 0-100)
    sk = [k for k in INDICATORS if k in sub]
    ax3.bar(sk, [sub[k] for k in sk], color=[BAR_COLORS[INDICATORS.index(k)] for k in sk])
    ax3.set_ylabel("Sub-score (0-100)", fontweight="bold")
    ax3.set_title("WQI Component Sub-scores", fontsize=12, fontweight="bold")
    ax3.set_ylim([0, 100]); ax3.grid(True, alpha=0.3)
    ax3.tick_params(axis="x", rotation=30)

    # 4. WQI on the 0-100 scale with quality thresholds
    ax4.barh(["WQI"], [wqi], color="#9370db")
    ax4.set_xlim([0, 100])
    for t, lbl, c in [(20, "Poor", "#ff0000"), (40, "Fair", "#ff7e00"),
                      (60, "Good", "#ffd400"), (80, "Excellent", "#00b050")]:
        ax4.axvline(t, color=c, linestyle="--", alpha=0.7)
    ax4.set_xlabel("WQI Score (0-100)", fontweight="bold")
    ax4.set_title("Overall Water Quality", fontsize=12, fontweight="bold")
    ax4.text(wqi, 0, f" {wqi:.1f}", va="center", fontweight="bold")
    ax4.grid(True, axis="x", alpha=0.3)

    fig.tight_layout()
    return viz.save_fig_with_preview(fig, save_path)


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
    # Per-index mean images (for the map) + scalar means (for charts/WQI).
    index_imgs = {ind: coll.select(ind).mean().clip(region) for ind in INDICATORS}
    means = {}
    for ind in INDICATORS:
        means[ind] = index_imgs[ind].reduceRegion(
            ee.Reducer.mean(), region, 500, maxPixels=1e9).get(ind).getInfo()

    wqi, sub = calculate_wqi(means.get("NDWI"), means.get("Turbidity"),
                             means.get("Chlorophyll"), means.get("TSM"), means.get("CDOM"))

    sid = outputs.new_session_id("water")
    b = viz.bounds_from_point(geo["lat"], geo["lon"], buffer_m)
    tc = coll.select(["B4", "B3", "B2"]).mean().clip(region)
    layers = [{"image": tc, "vis": {"min": 0, "max": 3000, "bands": ["B4", "B3", "B2"]},
               "name": "True Color"}]
    for ind in wanted:
        v = WATER_VIS[ind]
        layers.append({"image": index_imgs[ind],
                       "vis": {"min": v["min"], "max": v["max"], "palette": v["palette"]},
                       "name": ind, "opacity": 0.7, "legend_vis": v})
    files = {}
    files["map"] = viz.thematic_map(
        b["center"], b["southwest"], b["northeast"], layers,
        outputs.path_for(sid, "map.html"),
        marker_popup=f"<b>Water Quality</b><br>{geo['name']}<br>{start_year}-{end_year}",
        marker_color="blue", marker_icon="tint", boundary_color="blue")
    chart, preview = _charts(geo, start_year, end_year, means, wqi, sub,
                             outputs.path_for(sid, "chart.png"))
    files["chart"] = chart
    files["preview"] = preview

    shown = [k for k in wanted if means.get(k) is not None]
    summary = (f"Water quality for {geo['name']} ({start_year}-{end_year}, {n} scenes): "
               f"WQI {wqi:.1f}/100 ({_classify_wqi(wqi)}). "
               + ", ".join(f"{k}={means[k]:.3f}" for k in shown))
    return {"status": "completed", "tool": "lleo_water_quality", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"means": means, "wqi": round(wqi, 1),
                     "wqi_class": _classify_wqi(wqi),
                     "sub_scores": {k: round(v, 1) for k, v in sub.items()}},
            "files": files}
