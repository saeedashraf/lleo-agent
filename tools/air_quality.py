"""Air-quality tool. Faithful to LLEO's AirQualityProcessor: Sentinel-5P TROPOMI
collections per pollutant, mean composite, reduceRegion @5500 m, scaled values.
Adds the original per-pollutant thematic map layers (tuned ranges + legends) and
a multi-panel chart with a colour-scale strip. Synthetic AQI/temporal panels from
the original are intentionally omitted (they were placeholder data)."""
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
# Per-pollutant map vis (raw column densities) ported from air_quality_visualization.py
POLLUTANT_VIS = {
    "NO2": {"min": 0, "max": 0.0002,
            "palette": ["#000000", "#0000FF", "#800080", "#00FFFF", "#00FF00", "#FFFF00", "#FF0000"],
            "unit": "mol/m²", "label": "NO₂", "fmt": "e"},
    "SO2": {"min": 0.0, "max": 0.0005,
            "palette": ["#000000", "#808080", "#C0C0C0", "#FFFF00", "#FFA500", "#8B4513"],
            "unit": "mol/m²", "label": "SO₂", "fmt": "e"},
    "CO":  {"min": 0, "max": 0.05,
            "palette": ["#000000", "#0000FF", "#00FF00", "#FFFF00", "#FFA500", "#FF0000"],
            "unit": "mol/m²", "label": "CO", "fmt": "f"},
    "O3":  {"min": 0.0, "max": 0.15,
            "palette": ["#000000", "#800080", "#0000FF", "#00FF00", "#FFFF00", "#FF0000"],
            "unit": "mol/m²", "label": "O₃", "fmt": "f"},
    "CH4": {"min": 1750, "max": 1900,
            "palette": ["#0000FF", "#00FF00", "#FFFF00", "#FFA500", "#FF0000"],
            "unit": "ppb", "label": "CH₄", "fmt": "f"},
}
MAX_IMAGES = 36


def _charts(geo, start_date, end_date, keys, results, save_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.colors as mcolors
    import numpy as np

    labels = [k for k in keys if results[k]["value"] is not None]
    values = [results[k]["value"] for k in labels]
    units = [results[k]["unit"] for k in labels]
    colors = [POLLUTANT_VIS[k]["palette"][-1] for k in labels]

    fig = plt.figure(figsize=(16, 12))
    gs = fig.add_gridspec(3, 2, height_ratios=[5, 5, 1.2], hspace=0.4, wspace=0.3)
    ax1, ax2 = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    ax3, ax4 = fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[1, 1])
    ax_cb = fig.add_subplot(gs[2, :]); ax_cb.set_axis_off()
    fig.suptitle(f"Air Quality Analysis — {geo['name']}\n{start_date}..{end_date}  •  "
                 f"Sentinel-5P TROPOMI", fontsize=16, fontweight="bold", y=0.98)

    if not labels:
        ax1.text(0.5, 0.5, "No data available", ha="center", va="center", fontsize=14)
        fig.tight_layout()
        return viz.save_fig_with_preview(fig, save_path)

    # 1. Concentrations with units
    ax1.bar(labels, values, color=colors, edgecolor="white", linewidth=0.5)
    ax1.set_ylabel("Concentration (scaled)", fontweight="bold")
    ax1.set_title("Average Pollutant Concentrations", fontsize=12, fontweight="bold")
    ax1.grid(True, alpha=0.3, axis="y")
    for i, (v, u) in enumerate(zip(values, units)):
        ax1.text(i, v, f"{v:.2f}\n{u}", ha="center", va="bottom", fontsize=7, fontweight="bold")

    # 2. Relative distribution
    if sum(abs(v) for v in values) > 0:
        wedges, _, _ = ax2.pie(values, autopct="%1.1f%%", colors=colors, startangle=140)
        ax2.legend(wedges, [f"{l} ({u})" for l, u in zip(labels, units)],
                   title="Pollutants", loc="center left", bbox_to_anchor=(1.0, 0.5), fontsize=8)
    ax2.set_title("Relative Pollutant Distribution", fontsize=12, fontweight="bold")

    # 3. Scenes available per pollutant (data confidence)
    scenes = [results[k].get("scenes", 0) for k in labels]
    ax3.bar(labels, scenes, color=colors, edgecolor="white")
    ax3.set_ylabel("Scenes composited", fontweight="bold")
    ax3.set_title("Data Availability", fontsize=12, fontweight="bold")
    ax3.grid(True, alpha=0.3, axis="y")

    # 4. Fraction of each pollutant's reference max (raw value / vis max)
    fracs = []
    for k in labels:
        raw = results[k]["value"] / POLLUTANTS[k]["scale"]
        vmax = POLLUTANT_VIS[k]["max"] or 1
        fracs.append(min(raw / vmax * 100, 200))
    ax4.barh(labels, fracs, color=colors)
    ax4.axvline(100, color="black", linestyle="--", alpha=0.5)
    ax4.set_xlabel("% of reference max", fontweight="bold")
    ax4.set_title("Level vs Typical Reference Max", fontsize=12, fontweight="bold")
    ax4.grid(True, axis="x", alpha=0.3)

    # Bottom strip: colour-scale bars for every pollutant
    n = len(labels)
    cb_width = 0.8 / n
    for i, k in enumerate(labels):
        v = POLLUTANT_VIS[k]
        cax = fig.add_axes([0.1 + i * cb_width, 0.04, cb_width * 0.85, 0.025])
        cmap = mcolors.LinearSegmentedColormap.from_list(k, v["palette"], N=256)
        norm = mcolors.Normalize(vmin=v["min"], vmax=v["max"])
        cb = plt.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), cax=cax,
                          orientation="horizontal")
        cb.set_label(f"{v['label']} ({v['unit']})", fontsize=8, fontweight="bold")
        cb.ax.tick_params(labelsize=6)

    return viz.save_fig_with_preview(fig, save_path)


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

    results, pol_images = {}, {}
    for k in keys:
        c = POLLUTANTS[k]
        base = (ee.ImageCollection(c["collection"]).filterBounds(region)
                .filterDate(start_date, end_date).select(c["band"]))
        total = base.size().getInfo()
        if total == 0:
            results[k] = {"value": None, "unit": c["unit"], "scenes": 0}
            continue
        coll = base if total <= MAX_IMAGES else base.sort("system:time_start").limit(MAX_IMAGES)
        mean_img = coll.mean().clip(region)
        pol_images[k] = mean_img.rename(k)
        val = mean_img.reduceRegion(ee.Reducer.mean(), region, 5500, maxPixels=1e9) \
                      .get(c["band"]).getInfo()
        results[k] = {"value": (val * c["scale"]) if val is not None else None,
                      "unit": c["unit"], "scenes": total}

    sid = outputs.new_session_id("air")
    b = viz.bounds_from_point(geo["lat"], geo["lon"], buffer_m)
    files = {}
    layers = []
    for k in keys:
        if k not in pol_images:
            continue
        v = POLLUTANT_VIS[k]
        layers.append({"image": pol_images[k],
                       "vis": {"min": v["min"], "max": v["max"], "palette": v["palette"]},
                       "name": f"{v['label']} ({k})", "opacity": 0.7, "legend_vis": v})
    if layers:
        files["map"] = viz.thematic_map(
            b["center"], b["southwest"], b["northeast"], layers,
            outputs.path_for(sid, "map.html"),
            marker_popup=f"<b>Air Quality</b><br>{geo['name']}", marker_icon="cloud",
            boundary_color="red", zoom=9)
    chart, preview = _charts(geo, start_date, end_date, keys, results,
                             outputs.path_for(sid, "chart.png"))
    files["chart"] = chart
    files["preview"] = preview

    labels = [k for k in keys if results[k]["value"] is not None]
    parts = [f"{k}={results[k]['value']:.2f}{results[k]['unit']}" for k in labels] or ["no data"]
    summary = f"Air quality for {geo['name']} ({start_date}..{end_date}): " + ", ".join(parts)
    return {"status": "completed", "tool": "lleo_air_quality", "session_id": sid,
            "location": geo, "summary": summary, "data": results, "files": files}
