"""Resolve a place name -> {name, lat, lon, country}. Google Geocoding, with a
free Open-Meteo fallback when no Maps key is set."""
from __future__ import annotations
import urllib.parse
import urllib.request
import json
from .config import CONFIG


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


def geocode(place: str) -> dict:
    place = (place or "").strip()
    if not place:
        raise ValueError("Empty location.")

    if CONFIG.maps_api_key:
        q = urllib.parse.urlencode({"address": place, "key": CONFIG.maps_api_key})
        data = _get(f"https://maps.googleapis.com/maps/api/geocode/json?{q}")
        if data.get("status") == "OK" and data.get("results"):
            top = data["results"][0]
            loc = top["geometry"]["location"]
            country = ""
            for comp in top.get("address_components", []):
                if "country" in comp.get("types", []):
                    country = comp.get("long_name", "")
            return {"name": top.get("formatted_address", place),
                    "lat": loc["lat"], "lon": loc["lng"], "country": country}

    q = urllib.parse.urlencode({"name": place, "count": 1, "language": "en", "format": "json"})
    data = _get(f"https://geocoding-api.open-meteo.com/v1/search?{q}")
    results = data.get("results")
    if not results:
        raise ValueError(f"Could not geocode '{place}'.")
    top = results[0]
    return {"name": f"{top['name']}, {top.get('country', '')}".strip(", "),
            "lat": top["latitude"], "lon": top["longitude"],
            "country": top.get("country", "")}
