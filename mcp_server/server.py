"""LLEO MCP server — exposes the six LLEO capabilities as tools over local stdio.
No auth, no network endpoint: Claude (or any MCP client) launches this as a
subprocess. Each tool resolves a place name internally, runs the analysis, writes
artifacts to outputs/, and returns a readable summary + file paths."""
from __future__ import annotations
import os
import sys
import json

# Make the repo root importable when launched from anywhere.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp.server.fastmcp import FastMCP
from tools import ndvi, air_quality, water_quality, weather, business_location, animation

mcp = FastMCP("lleo")


def _fmt(result: dict) -> str:
    if result.get("status") != "completed":
        return f"[{result.get('tool','tool')}] FAILED: {result.get('summary','unknown error')}"
    lines = [result["summary"], ""]
    files = result.get("files") or {}
    if files:
        lines.append("Files written:")
        for k, v in files.items():
            lines.append(f"  - {k}: {v}")
    data = result.get("data")
    if data:
        lines.append("")
        lines.append("data: " + json.dumps(data, default=str)[:1200])
    return "\n".join(lines)


def _safe(fn, **kw) -> str:
    try:
        return _fmt(fn(**kw))
    except Exception as e:  # surface to the agent so it can iterate
        return f"ERROR: {type(e).__name__}: {e}"


@mcp.tool()
def lleo_ndvi(location: str, start_year: int, end_year: int) -> str:
    """Vegetation / land-use change (NDVI) from Sentinel-2 for a place between two
    years. Use for greening, browning, deforestation, agriculture, land-use change.
    Pass concrete years (resolve 'today' before calling). Returns a map + chart."""
    return _safe(ndvi.run, location=location, start_year=start_year, end_year=end_year)


@mcp.tool()
def lleo_air_quality(location: str, start_date: str, end_date: str,
                     pollutants: list[str] | None = None) -> str:
    """Air quality from Sentinel-5P (NO2, SO2, CO, O3, CH4) for a place over a date
    range (YYYY-MM-DD). Optionally pass a subset of pollutants. Returns map + chart."""
    return _safe(air_quality.run, location=location, start_date=start_date,
                 end_date=end_date, pollutants=pollutants)


@mcp.tool()
def lleo_water_quality(location: str, start_year: int, end_year: int,
                       indicators: list[str] | None = None) -> str:
    """Water quality from Sentinel-2 (NDWI, Turbidity, Chlorophyll, TSM, CDOM) for a
    water body / coastal area between two years. Returns map + chart."""
    return _safe(water_quality.run, location=location, start_year=start_year,
                 end_year=end_year, indicators=indicators)


@mcp.tool()
def lleo_weather(location: str) -> str:
    """Current conditions + 5-day forecast for a place via OpenWeather. Direct API
    query, no satellite. Returns a summary + forecast chart."""
    return _safe(weather.run, location=location)


@mcp.tool()
def lleo_business(location: str, business_type: str = "", keyword: str = "",
                  radius: int = 2000) -> str:
    """Find businesses / points of interest near a place via Google Places. Returns
    a ranked list (rating, address, status) + a markers map."""
    return _safe(business_location.run, location=location, business_type=business_type,
                 keyword=keyword, radius=radius)


@mcp.tool()
def lleo_animation(location: str, start_year: int, end_year: int,
                   start_month: int = 1, end_month: int = 12, fps: int = 3) -> str:
    """Satellite timelapse GIF (Sentinel-2 monthly median) for a place over a month
    range. Heavy/slow (minutes). Area is capped at 50x50 km. Returns a GIF + preview."""
    return _safe(animation.run, location=location, start_year=start_year, end_year=end_year,
                 start_month=start_month, end_month=end_month, fps=fps)


if __name__ == "__main__":
    mcp.run()  # stdio transport
