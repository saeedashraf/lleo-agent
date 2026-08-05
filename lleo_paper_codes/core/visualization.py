"""Small, dependency-light visualization helpers: matplotlib charts (PNG) and
folium maps (HTML) with Earth Engine tile layers."""
from __future__ import annotations
from typing import List, Tuple, Optional


def ee_map(center: Tuple[float, float], layers: List[tuple], save_path: str,
           zoom: int = 12) -> str:
    """layers: list of (ee.Image, vis_params dict, name). Writes an HTML map."""
    import folium
    import ee

    def _add(self, img, vis, name):
        mid = ee.Image(img).getMapId(vis)
        folium.raster_layers.TileLayer(
            tiles=mid["tile_fetcher"].url_format, attr="Google Earth Engine",
            name=name, overlay=True, control=True,
        ).add_to(self)

    folium.Map.add_ee_layer = _add
    m = folium.Map(location=[center[0], center[1]], zoom_start=zoom,
                   tiles="CartoDB positron")
    for img, vis, name in layers:
        m.add_ee_layer(img, vis, name)
    folium.LayerControl().add_to(m)
    m.save(save_path)
    return save_path


ESRI_SATELLITE = ("https://server.arcgisonline.com/ArcGIS/rest/services/"
                  "World_Imagery/MapServer/tile/{z}/{y}/{x}")


def bounds_from_point(lat: float, lon: float, buffer_m: float) -> dict:
    """Local bbox around a point (no Earth Engine call). Returns center/southwest/
    northeast (lat, lon tuples) and bbox (west, south, east, north)."""
    import math
    R = 6_378_137.0
    dlat = math.degrees(buffer_m / R)
    dlon = math.degrees(buffer_m / (R * math.cos(math.radians(lat))))
    return {"center": (lat, lon),
            "southwest": (lat - dlat, lon - dlon),
            "northeast": (lat + dlat, lon + dlon),
            "bbox": (lon - dlon, lat - dlat, lon + dlon, lat + dlat)}


def _legend_html(vis: dict, idx: int = 0) -> str:
    """Compact vertical colour-scale legend (ported from the LLEO viz modules).
    vis keys: palette, min, max, label, unit, optional fmt ('f' or 'e')."""
    palette = vis["palette"]
    n = len(palette)
    stops = ", ".join(f"{palette[i]} {int(i / (n - 1) * 100)}%" for i in range(n))
    left_px = 12 + idx * 58
    fmt = vis.get("fmt", "f")

    def _f(v: float) -> str:
        if abs(v) >= 100:
            return f"{v:.0f}"
        if abs(v) >= 1:
            return f"{v:.2f}"
        return f"{v:.1e}" if fmt == "e" else f"{v:.2f}"

    label = str(vis.get("label", "")).replace("\n", "<br>")
    return f"""
    <div style="position: fixed; bottom: 30px; left: {left_px}px; z-index: 1000;
        background: rgba(255,255,255,0.92); border-radius: 6px; padding: 6px 8px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.3); font-family: Arial, sans-serif; width: 46px;">
        <div style="font-size: 11px; font-weight: 700; text-align: center;
                    margin-bottom: 4px; line-height: 1.1;">{label}</div>
        <div style="font-size: 9px; text-align: right; color: #333; font-weight: 600;">{_f(vis['max'])}</div>
        <div style="width: 22px; height: 120px; margin: 0 auto;
                    background: linear-gradient(to bottom, {stops});
                    border: 1px solid #999; border-radius: 2px;"></div>
        <div style="font-size: 9px; text-align: right; color: #333; font-weight: 600;">{_f(vis['min'])}</div>
        <div style="font-size: 8px; text-align: center; margin-top: 3px;
                    color: #666; font-weight: 600;">{vis.get('unit','')}</div>
    </div>"""


def thematic_map(center: Tuple[float, float], sw: Tuple[float, float],
                 ne: Tuple[float, float], layers: List[dict], save_path: str,
                 marker_popup: str = "", marker_color: str = "blue",
                 marker_icon: str = "info-sign", boundary_color: str = "red",
                 zoom: int = 12) -> str:
    """Rich folium map: OSM + Esri satellite base, one EE TileLayer per entry in
    `layers`, optional per-layer colour legend, dashed analysis boundary, a centre
    marker, and a layer control.

    Each layer dict: {image, vis, name, opacity?, legend_vis?}. `vis` is the EE
    getMapId dict (min/max/palette or bands); `legend_vis` (optional) drives the
    colour-scale legend (palette/min/max/label/unit/fmt)."""
    import folium
    import ee

    m = folium.Map(location=list(center), zoom_start=zoom)
    folium.TileLayer("OpenStreetMap").add_to(m)
    folium.TileLayer(tiles=ESRI_SATELLITE, attr="© Esri", name="Satellite",
                     overlay=False, control=True).add_to(m)

    legend_idx = 0
    for ly in layers:
        try:
            mid = ee.Image(ly["image"]).getMapId(ly["vis"])
            folium.raster_layers.TileLayer(
                tiles=mid["tile_fetcher"].url_format, attr="Google Earth Engine",
                name=ly["name"], overlay=True, control=True,
                opacity=ly.get("opacity", 1.0)).add_to(m)
            if ly.get("legend_vis"):
                m.get_root().html.add_child(
                    folium.Element(_legend_html(ly["legend_vis"], legend_idx)))
                legend_idx += 1
        except Exception:
            continue

    folium.Rectangle(bounds=[list(sw), list(ne)], color=boundary_color, weight=2,
                     fill=False, dash_array="5, 5").add_to(m)
    if marker_popup:
        folium.Marker(list(center), popup=marker_popup,
                      icon=folium.Icon(color=marker_color, icon=marker_icon)).add_to(m)
    m.add_child(folium.LayerControl())
    m.save(save_path)
    return save_path


def save_fig_with_preview(fig, save_path: str, dpi: int = 100,
                          preview_dpi: int = 50) -> Tuple[str, str]:
    """Save a matplotlib figure at full res plus a low-DPI *_preview.png thumbnail."""
    import matplotlib.pyplot as plt
    fig.savefig(save_path, dpi=dpi, bbox_inches="tight")
    preview = save_path.replace(".png", "_preview.png")
    fig.savefig(preview, dpi=preview_dpi, bbox_inches="tight")
    plt.close(fig)
    return save_path, preview


def bar_chart(labels: List[str], values: List[float], title: str, ylabel: str,
              save_path: str, colors: Optional[List[str]] = None) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=130)
    ax.bar(labels, values, color=colors or "#1D9E75")
    ax.set_title(title, fontsize=13, weight="bold")
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(save_path)
    plt.close(fig)
    return save_path


def line_chart(x: List[str], series: List[Tuple[str, List[float]]], title: str,
               ylabel: str, save_path: str) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 4.5), dpi=130)
    for name, ys in series:
        ax.plot(x, ys, marker="o", label=name)
    ax.set_title(title, fontsize=13, weight="bold")
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.3)
    if len(series) > 1:
        ax.legend()
    for lbl in ax.get_xticklabels():
        lbl.set_rotation(45)
        lbl.set_ha("right")
    fig.tight_layout()
    fig.savefig(save_path)
    plt.close(fig)
    return save_path
