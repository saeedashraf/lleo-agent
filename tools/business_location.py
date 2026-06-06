"""Business / POI tool — Google Places searchText (New), faithful to LLEO's
BusinessLocationProcessor: locationBias circle + radius, ranked by relevance."""
from __future__ import annotations
import json
import urllib.request
from core.config import CONFIG
from core.geocoding import geocode
from core import outputs

URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ("places.displayName,places.formattedAddress,places.location,places.rating,"
          "places.userRatingCount,places.priceLevel,places.types,"
          "places.businessStatus,places.websiteUri,places.nationalPhoneNumber")


def run(location: str, business_type: str = "", keyword: str = "", radius: int = 2000,
        lat: float = None, lon: float = None) -> dict:
    if not CONFIG.places_api_key:
        return {"status": "failed", "tool": "lleo_business",
                "summary": "GOOGLE_PLACES_API_KEY (or GOOGLE_MAPS_API_KEY) is not set."}
    geo = {"name": location, "lat": lat, "lon": lon}
    if lat is None or lon is None:
        geo = geocode(location)

    parts = [p for p in (keyword, business_type) if p]
    parts.append(f"in {geo['name']}" if geo.get("name") else f"near {geo['lat']},{geo['lon']}")
    text_query = " ".join(parts) if parts else f"businesses near {geo['name']}"

    body = json.dumps({
        "textQuery": text_query,
        "locationBias": {"circle": {"center": {"latitude": geo["lat"],
                         "longitude": geo["lon"]}, "radius": radius}},
        "maxResultCount": 20, "rankPreference": "RELEVANCE",
    }).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "X-Goog-Api-Key": CONFIG.places_api_key,
        "X-Goog-FieldMask": FIELDS,
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)

    places = []
    for p in data.get("places", []):
        places.append({
            "name": p.get("displayName", {}).get("text"),
            "address": p.get("formattedAddress"),
            "rating": p.get("rating"), "reviews": p.get("userRatingCount"),
            "status": p.get("businessStatus"), "website": p.get("websiteUri"),
            "phone": p.get("nationalPhoneNumber"),
            "lat": p.get("location", {}).get("latitude"),
            "lon": p.get("location", {}).get("longitude"),
        })

    sid = outputs.new_session_id("business")
    files = {}
    try:  # optional folium markers map
        import folium
        m = folium.Map(location=[geo["lat"], geo["lon"]], zoom_start=14,
                       tiles="CartoDB positron")
        for pl in places:
            if pl["lat"] and pl["lon"]:
                folium.Marker([pl["lat"], pl["lon"]],
                              popup=f"{pl['name']} ({pl['rating']}★)").add_to(m)
        path = outputs.path_for(sid, "map.html")
        m.save(path)
        files["map"] = path
    except Exception:
        pass

    top = places[:5]
    summary = (f"Found {len(places)} places for '{text_query}'. Top: "
               + "; ".join(f"{p['name']} ({p['rating']}★)" for p in top)) if places \
        else f"No places found for '{text_query}'."
    return {"status": "completed", "tool": "lleo_business", "session_id": sid,
            "location": geo, "summary": summary,
            "data": {"query": text_query, "count": len(places), "places": places},
            "files": files}
