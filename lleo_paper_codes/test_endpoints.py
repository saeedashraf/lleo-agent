#!/usr/bin/env python3
"""End-to-end smoke test for all six LLEO tools.

Goals (per request):
  • Exercise every endpoint against the REAL services on each run.
  • Refuse to pass on a fallback: a config preflight fails if any key/credential
    is missing, and each geocoded call must resolve via Google (not Open-Meteo).
  • Randomly vary the configuration (location / years / pollutants / ...) each run,
    drawn from curated pools that reliably have data, so a green run is meaningful.
  • Assert every expected artifact (map.html / chart.png / preview.png / gif / json)
    was written and is non-trivial in size, plus sanity-check the returned data.

Usage:
  python test_endpoints.py                  # all endpoints, fresh random config
  python test_endpoints.py --seed 42        # reproducible config
  python test_endpoints.py --runs 3         # 3 randomized rounds
  python test_endpoints.py --only weather,business
  python test_endpoints.py --skip animation # animation is the slow one (EE thumbnails)
  python test_endpoints.py --list

Exit code is non-zero if any check fails. Note: the Earth-Engine tools consume EE
quota on every run — use --skip / --only to limit when iterating.
"""
from __future__ import annotations
import argparse
import os
import secrets
import sys
import traceback
from random import Random

# Make the repo root importable when launched from anywhere.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.config import CONFIG
from core import geocoding, gcp_auth
from tools import ndvi, air_quality, water_quality, weather, business_location, animation


def _setup_console():
    """UTF-8 output (place names contain non-ASCII) + ANSI colours where supported."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.SetConsoleMode(k.GetStdHandle(-11), 7)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        except Exception:
            return False
    return True


_COLOR = _setup_console() and sys.stdout.isatty()

ALL = ["weather", "business", "ndvi", "water", "air", "animation"]

# ── Curated input pools (chosen to reliably have data) ───────────────────────
LAND = ["Sacramento", "Fresno, California", "Phoenix, Arizona", "Madrid, Spain",
        "Rome, Italy", "Cairo, Egypt", "Nairobi, Kenya", "Lahore, Pakistan"]
WATER = ["Lake Tahoe", "Lake Geneva, Switzerland", "Lake Balaton, Hungary",
         "Lake Como, Italy", "Lake Mead, Nevada"]
URBAN_AIR = ["Beijing, China", "Delhi, India", "Los Angeles", "Milan, Italy",
             "Tehran, Iran", "Jakarta, Indonesia", "Mexico City"]
CITIES = ["Zurich", "Lisbon", "Oakland", "Barcelona", "Vienna", "Toronto", "Singapore"]
KEYWORDS = ["coffee", "hotels", "restaurants", "pharmacy", "gym", "bookstore"]
CLEAR_SKIES = ["Dubai", "Phoenix, Arizona", "Cairo, Egypt", "Las Vegas", "Riyadh"]
POLLUTANTS = ["NO2", "SO2", "CO", "O3", "CH4"]
MONTH_LAST = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30,
              7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}

if _COLOR:
    GREEN, RED, YELLOW, DIM, RESET = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m"
else:
    GREEN = RED = YELLOW = DIM = RESET = ""


class CheckError(AssertionError):
    pass


def need(cond, msg):
    if not cond:
        raise CheckError(msg)


def kb(path):
    return os.path.getsize(path) / 1024 if os.path.exists(path) else 0


def check_files(result, expected):
    """expected: {file_key: min_bytes}. Asserts each exists and is big enough."""
    files = result.get("files") or {}
    shown = []
    for key, min_bytes in expected.items():
        need(key in files, f"missing output '{key}' (files: {list(files)})")
        p = files[key]
        need(os.path.exists(p), f"output '{key}' path does not exist: {p}")
        size = os.path.getsize(p)
        need(size >= min_bytes, f"output '{key}' too small ({size}B < {min_bytes}B): {p}")
        shown.append(f"{key} {kb(p):.0f}KB")
    return shown


def check_completed_and_geocoded(result):
    need(result.get("status") == "completed",
         f"status != completed: {result.get('summary')}")
    need(geocoding.LAST_METHOD == "google",
         f"geocoding fell back to '{geocoding.LAST_METHOD}' instead of Google")


# ── Per-endpoint tests ───────────────────────────────────────────────────────

def t_weather(rng):
    loc = rng.choice(CITIES)
    geocoding.LAST_METHOD = None
    r = weather.run(loc)
    check_completed_and_geocoded(r)
    files = check_files(r, {"map": 1500, "chart": 8000, "preview": 3000})
    d = r["data"]
    need(d.get("forecast_temps"), "no forecast temps returned")
    need(d.get("sunrise") and d.get("sunset"), "sunrise/sunset missing (enriched data)")
    # map must carry the OpenWeatherMap tile overlays (not a plain map)
    need("tile.openweathermap.org" in open(r["files"]["map"], encoding="utf-8").read(),
         "weather map missing OpenWeatherMap tile overlays")
    return {"config": f"loc={loc!r}", "files": files}


def t_business(rng):
    loc, kw = rng.choice(CITIES), rng.choice(KEYWORDS)
    radius = rng.choice([1000, 2000, 3000])
    need(bool(CONFIG.places_api_key), "GOOGLE_PLACES_API_KEY unset -> would use OAuth fallback")
    geocoding.LAST_METHOD = None
    r = business_location.run(loc, keyword=kw, radius=radius)
    check_completed_and_geocoded(r)
    files = check_files(r, {"map": 1500, "chart": 8000, "preview": 3000})
    d = r["data"]
    need(d.get("count", 0) >= 1, f"no places found for {kw!r} in {loc!r}")
    need(d["places"][0].get("name"), "first place has no name")
    html = open(r["files"]["map"], encoding="utf-8").read()
    need("L.circle" in html, "business map missing search-radius circle")
    return {"config": f"loc={loc!r} kw={kw!r} r={radius}", "files": files}


def t_ndvi(rng):
    loc = rng.choice(LAND)
    sy = rng.randint(2019, 2022)
    ey = min(2024, sy + rng.randint(1, 3))
    geocoding.LAST_METHOD = None
    r = ndvi.run(loc, sy, ey)
    check_completed_and_geocoded(r)
    files = check_files(r, {"map": 1500, "chart": 8000, "preview": 3000})
    d = r["data"]
    need(len(d.get("class_pct_start", [])) == 4 and len(d.get("class_pct_end", [])) == 4,
         "NDVI class percentages not present (4 classes expected)")
    need(d["trend"] in ("greening", "browning", "stable"), f"bad trend {d.get('trend')}")
    need(sum(d["class_pct_end"]) > 50, "NDVI class percentages do not sum to a full area")
    return {"config": f"loc={loc!r} {sy}->{ey}", "files": files}


def t_water(rng):
    loc = rng.choice(WATER)
    sy = rng.randint(2020, 2022)
    ey = min(2024, sy + rng.randint(1, 2))
    geocoding.LAST_METHOD = None
    r = water_quality.run(loc, sy, ey)
    check_completed_and_geocoded(r)
    files = check_files(r, {"map": 1500, "chart": 8000, "preview": 3000})
    d = r["data"]
    need(0 <= d.get("wqi", -1) <= 100, f"WQI out of range: {d.get('wqi')}")
    need(len(d.get("means", {})) == 5, "expected 5 water indices")
    return {"config": f"loc={loc!r} {sy}->{ey} WQI={d['wqi']}", "files": files}


def t_air(rng):
    loc = rng.choice(URBAN_AIR)
    yr = rng.randint(2022, 2024)
    sm = rng.randint(1, 8)
    em = min(12, sm + rng.randint(2, 4))
    start, end = f"{yr}-{sm:02d}-01", f"{yr}-{em:02d}-{MONTH_LAST[em]:02d}"
    subset = rng.sample(POLLUTANTS, rng.randint(3, 5))
    geocoding.LAST_METHOD = None
    r = air_quality.run(loc, start, end, pollutants=subset)
    check_completed_and_geocoded(r)
    files = check_files(r, {"map": 1500, "chart": 8000, "preview": 3000})
    have = [k for k, v in r["data"].items() if v.get("value") is not None]
    need(have, f"no pollutant returned a value for {loc!r} {start}..{end}")
    return {"config": f"loc={loc!r} {start}..{end} pollutants={subset} -> {have}",
            "files": files}


def t_animation(rng):
    loc = rng.choice(CLEAR_SKIES)
    yr = rng.choice([2023, 2024])
    sm = rng.randint(1, 10)
    em = sm + 1  # 2 frames keeps it quick
    geocoding.LAST_METHOD = None
    r = animation.run(loc, yr, yr, start_month=sm, end_month=em, fps=2,
                      dimension=512, half_size_m=6000)
    check_completed_and_geocoded(r)
    files = check_files(r, {"animation": 40000, "preview": 8000, "summary": 80})
    d = r["data"]
    need(d.get("frames") == 2, f"expected 2 frames, got {d.get('frames')}")
    need(len(d.get("scenes_per_month", [])) == 2, "scenes_per_month length mismatch")
    return {"config": f"loc={loc!r} {sm}-{em}/{yr} (2 frames, 12km, 512px)", "files": files}


TESTS = {"weather": t_weather, "business": t_business, "ndvi": t_ndvi,
         "water": t_water, "air": t_air, "animation": t_animation}


# ── Preflight: refuse to run if a fallback could be silently taken ───────────

def preflight():
    print("Preflight (no-fallback config check):")
    checks = [
        ("GOOGLE_MAPS_API_KEY set (geocoding -> Google)", bool(CONFIG.maps_api_key)),
        ("GOOGLE_PLACES_API_KEY set (Places -> key path)", bool(CONFIG.places_api_key)),
        ("OPENWEATHER_API_KEY set (weather)", bool(CONFIG.openweather_api_key)),
        ("service-account JSON exists (Earth Engine)", bool(CONFIG.ee_credentials)
         and os.path.exists(CONFIG.ee_credentials)),
    ]
    ok = True
    for label, passed in checks:
        print(f"  [{GREEN+'PASS'+RESET if passed else RED+'FAIL'+RESET}] {label}")
        ok = ok and passed
    # JSON must actually mint a token (else EE/Places-OAuth would fall back)
    try:
        token_ok = bool(gcp_auth.access_token())
    except Exception as e:
        token_ok = False
        print(f"  [{RED}FAIL{RESET}] service-account JSON mints an OAuth token -> {type(e).__name__}: {e}")
    else:
        print(f"  [{GREEN+'PASS'+RESET if token_ok else RED+'FAIL'+RESET}] service-account JSON mints an OAuth token")
    ok = ok and token_ok
    if not ok:
        print(f"\n{RED}Preflight failed — fix .env before running (a missing key would force a fallback).{RESET}")
    return ok


def main():
    ap = argparse.ArgumentParser(description="LLEO end-to-end endpoint tests")
    ap.add_argument("--seed", type=int, default=None, help="reproducible random config")
    ap.add_argument("--runs", type=int, default=1, help="number of randomized rounds")
    ap.add_argument("--only", default="", help="comma list: " + ",".join(ALL))
    ap.add_argument("--skip", default="", help="comma list to skip")
    ap.add_argument("--list", action="store_true", help="list endpoints and exit")
    args = ap.parse_args()

    if args.list:
        print("Endpoints:", ", ".join(ALL))
        return 0

    selected = [t for t in (args.only.split(",") if args.only else ALL)
                if t.strip() in TESTS and t.strip() not in args.skip.split(",")]
    selected = [t.strip() for t in selected]
    if not selected:
        print("Nothing selected."); return 1

    if not preflight():
        return 2

    seed = args.seed if args.seed is not None else secrets.randbelow(1 << 31)
    print(f"\nSeed: {seed}   Rounds: {args.runs}   Endpoints: {', '.join(selected)}\n")

    results = []
    for rnd in range(1, args.runs + 1):
        rng = Random(seed + rnd)
        print(f"-- Round {rnd}/{args.runs} " + "-" * 40)
        for name in selected:
            try:
                info = TESTS[name](rng)
                results.append((rnd, name, True, info["config"], info["files"], None))
                print(f"  {GREEN}PASS{RESET} {name:10} {DIM}{info['config']}{RESET}")
                print(f"       {DIM}artifacts: {', '.join(info['files'])}{RESET}")
            except Exception as e:
                tb = "".join(traceback.format_exception_only(type(e), e)).strip()
                results.append((rnd, name, False, "", [], tb))
                print(f"  {RED}FAIL{RESET} {name:10} {RED}{tb}{RESET}")
        print()

    passed = sum(1 for _, _, ok, *_ in results if ok)
    total = len(results)
    print("=" * 56)
    print(f"Summary: {GREEN}{passed} passed{RESET}, "
          f"{(RED if total - passed else DIM)}{total - passed} failed{RESET}, {total} total")
    if total - passed:
        print("Failures:")
        for rnd, name, ok, _, _, tb in results:
            if not ok:
                print(f"  round {rnd} {name}: {tb}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
