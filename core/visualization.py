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
