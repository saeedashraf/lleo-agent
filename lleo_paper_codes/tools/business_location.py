"""Business / POI tool — Google Places searchText (New), faithful to LLEO's
BusinessLocationProcessor + visualization: locationBias circle + radius, ranked
by relevance, rating-coloured markers with type icons + a search-radius circle,
and a 4-panel dashboard (top-by-rating, rating distribution, distance histogram,
most-reviewed). Authenticates via a Places key or the service-account JSON (OAuth)."""
from __future__ import annotations
import json
import urllib.request
from core.config import CONFIG
from core.geocoding import geocode
from core import outputs, visualization as viz, gcp_auth

URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ("places.displayName,places.formattedAddress,places.location,places.rating,"
          "places.userRatingCount,places.priceLevel,places.types,"
          "places.businessStatus,places.websiteUri,places.nationalPhoneNumber")
PRICE_MAP = {"PRICE_LEVEL_FREE": "Free", "PRICE_LEVEL_INEXPENSIVE": "$",
             "PRICE_LEVEL_MODERATE": "$$", "PRICE_LEVEL_EXPENSIVE": "$$$",
             "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$"}
TYPE_ICONS = {"restaurant": "cutlery", "cafe": "coffee", "coffee": "coffee", "bar": "glass",
              "bank": "usd", "hospital": "plus-sign", "pharmacy": "medkit", "school": "education",
              "gas_station": "road", "hotel": "bed", "lodging": "bed", "shopping_mall": "shopping-cart",
              "gym": "heart", "library": "book", "parking": "road", "atm": "credit-card",
              "store": "shopping-cart", "shop": "shopping-cart"}


def _icon_for(types):
    for t in types or []:
        for key, icon in TYPE_ICONS.items():
            if key in t.lower():
                return icon
    return "info-sign"


def _make_map(places, geo, radius, save_path):
    import folium
    m = folium.Map(location=[geo["lat"], geo["lon"]], zoom_start=14)
    folium.TileLayer("OpenStreetMap").add_to(m)
    for p in places:
        if not (p.get("lat") and p.get("lon")):
            continue
        r = p.get("rating")
        color = ("green" if r and r >= 4 else "orange" if r and r >= 3 else
                 "red" if r else "blue")
        parts = [f"<b>{p['name']}</b>"]
        if r:
            parts.append(f"Rating: {r} ⭐ ({p.get('reviews', 0)} reviews)")
        if p.get("price"):
            parts.append(f"Price: {p['price']}")
        parts.append(f"Address: {p.get('address', '')}")
        if p.get("phone"):
            parts.append(f"Phone: {p['phone']}")
        if p.get("website"):
            parts.append(f"<a href='{p['website']}' target='_blank'>Website</a>")
        if p.get("types"):
            parts.append(f"Type: {', '.join(p['types'][:3])}")
        folium.Marker([p["lat"], p["lon"]], popup=folium.Popup("<br>".join(parts), max_width=320),
                      icon=folium.Icon(color=color, icon=_icon_for(p.get("types")))).add_to(m)
    folium.Circle([geo["lat"], geo["lon"]], radius=radius, color="blue", fill=False,
                  weight=2, dash_array="5, 5", popup=f"Search Radius: {radius}m").add_to(m)
    folium.Marker([geo["lat"], geo["lon"]], popup=f"<b>Search Center</b><br>{geo['name']}",
                  icon=folium.Icon(color="darkblue", icon="star")).add_to(m)
    m.save(save_path)
    return save_path


def _make_charts(places, geo, title, save_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(15, 10))
    fig.suptitle(f"Business Location Analysis: {title}\n{geo['name']}",
                 fontsize=16, fontweight="bold")
    rated = [p for p in places if p.get("rating")]

    # 1. Top 10 by rating (or type distribution fallback)
    if rated:
        top = sorted(rated, key=lambda p: p["rating"], reverse=True)[:10]
        ax1.barh([p["name"][:25] for p in top][::-1], [p["rating"] for p in top][::-1], color="skyblue")
        ax1.set_xlabel("Rating", fontweight="bold"); ax1.set_xlim(0, 5)
        ax1.set_title("Top 10 Businesses by Rating", fontsize=12, fontweight="bold")
        ax1.grid(True, alpha=0.3, axis="x")
    else:
        tc = {}
        for p in places:
            for t in (p.get("types") or ["Unknown"])[:1]:
                tc[t] = tc.get(t, 0) + 1
        srt = sorted(tc.items(), key=lambda x: x[1], reverse=True)[:5]
        ax1.bar([t[0][:20] for t in srt], [t[1] for t in srt], color="skyblue")
        ax1.set_ylabel("Count", fontweight="bold"); ax1.tick_params(axis="x", rotation=45)
        ax1.set_title("Business Types Distribution", fontsize=12, fontweight="bold")

    # 2. Rating distribution pie
    if rated:
        counts = np.histogram([p["rating"] for p in rated], bins=[0, 2, 3, 4, 5])[0]
        labels = ["Poor (0-2)", "Fair (2-3)", "Good (3-4)", "Excellent (4-5)"]
        colors = ["#ff0000", "#ff7e00", "#ffff00", "#00e400"]
        nz = [i for i, c in enumerate(counts) if c > 0]
        if nz:
            ax2.pie([counts[i] for i in nz], labels=[labels[i] for i in nz],
                    autopct="%1.1f%%", colors=[colors[i] for i in nz])
        ax2.set_title("Rating Distribution", fontsize=12, fontweight="bold")
    else:
        ax2.text(0.5, 0.5, f"{len(places)} businesses found", ha="center", va="center", fontsize=14)
        ax2.set_title("Rating Distribution", fontsize=12, fontweight="bold")

    # 3. Distance histogram
    dists = []
    for p in places:
        if p.get("lat") and p.get("lon"):
            dlat = (p["lat"] - geo["lat"]) * 111
            dlon = (p["lon"] - geo["lon"]) * 111 * np.cos(np.radians(geo["lat"]))
            dists.append((dlat ** 2 + dlon ** 2) ** 0.5)
    if dists:
        ax3.hist(dists, bins=10, color="coral", edgecolor="black")
        ax3.set_xlabel("Distance from Center (km)", fontweight="bold")
        ax3.set_ylabel("Count", fontweight="bold")
    ax3.set_title("Distance Distribution", fontsize=12, fontweight="bold")
    ax3.grid(True, alpha=0.3, axis="y")

    # 4. Top 10 most-reviewed
    if rated:
        top = sorted(rated, key=lambda p: p.get("reviews", 0) or 0, reverse=True)[:10]
        ax4.barh([p["name"][:15] for p in top][::-1], [p.get("reviews", 0) for p in top][::-1],
                 color="coral")
        ax4.set_xlabel("Review Count", fontweight="bold")
        ax4.set_title("Top 10 Most Reviewed", fontsize=12, fontweight="bold")
        ax4.grid(True, alpha=0.3, axis="x")
    else:
        ax4.text(0.5, 0.5, f"Total Found: {len(places)}", ha="center", va="center",
                 fontsize=18, fontweight="bold")
        ax4.axis("off")
        ax4.set_title("Summary", fontsize=12, fontweight="bold")

    fig.tight_layout()
    return viz.save_fig_with_preview(fig, save_path)


def run(location: str, business_type: str = "", keyword: str = "", radius: int = 2000,
        lat: float = None, lon: float = None) -> dict:
    if CONFIG.places_api_key:
        auth_headers = {"X-Goog-Api-Key": CONFIG.places_api_key}
    else:
        token = gcp_auth.access_token()
        if token:
            auth_headers = {"Authorization": f"Bearer {token}",
                            "X-Goog-User-Project": CONFIG.gcp_project}
        else:
            return {"status": "failed", "tool": "lleo_business",
                    "summary": "Places needs either GOOGLE_PLACES_API_KEY (or "
                    "GOOGLE_MAPS_API_KEY), or the service-account JSON with "
                    "\"Places API (New)\" + billing enabled on the project."}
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
        **auth_headers,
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
            "price": PRICE_MAP.get(p.get("priceLevel")), "types": p.get("types"),
            "status": p.get("businessStatus"), "website": p.get("websiteUri"),
            "phone": p.get("nationalPhoneNumber"),
            "lat": p.get("location", {}).get("latitude"),
            "lon": p.get("location", {}).get("longitude"),
        })

    sid = outputs.new_session_id("business")
    files = {}
    try:
        files["map"] = _make_map(places, geo, radius, outputs.path_for(sid, "map.html"))
    except Exception:
        pass
    try:
        chart, preview = _make_charts(places, geo, (keyword or business_type or "Businesses"),
                                      outputs.path_for(sid, "chart.png"))
        files["chart"] = chart
        files["preview"] = preview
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
