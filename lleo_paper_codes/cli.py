#!/usr/bin/env python3
"""Local runner to test tools without an MCP client.

Examples:
    python cli.py weather "Lisbon"
    python cli.py ndvi "Central Park, New York" 2023 2024
    python cli.py air "Beocin, Serbia" 2024-01-01 2024-08-31
    python cli.py water "Lake Geneva" 2022 2024
    python cli.py business "Oakland" --keyword "blue bottle coffee"
    python cli.py animation "Dubai airport" 2024 2025 --start-month 3 --end-month 6
"""
import argparse, json
from tools import ndvi, air_quality, water_quality, weather, business_location, animation


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ndvi"); p.add_argument("location"); p.add_argument("start_year", type=int); p.add_argument("end_year", type=int)
    p = sub.add_parser("water"); p.add_argument("location"); p.add_argument("start_year", type=int); p.add_argument("end_year", type=int)
    p = sub.add_parser("air"); p.add_argument("location"); p.add_argument("start_date"); p.add_argument("end_date")
    p = sub.add_parser("weather"); p.add_argument("location")
    p = sub.add_parser("business"); p.add_argument("location"); p.add_argument("--business-type", default=""); p.add_argument("--keyword", default=""); p.add_argument("--radius", type=int, default=2000)
    p = sub.add_parser("animation"); p.add_argument("location"); p.add_argument("start_year", type=int); p.add_argument("end_year", type=int); p.add_argument("--start-month", type=int, default=1); p.add_argument("--end-month", type=int, default=12); p.add_argument("--fps", type=int, default=3)
    a = ap.parse_args()

    if a.cmd == "ndvi": r = ndvi.run(a.location, a.start_year, a.end_year)
    elif a.cmd == "water": r = water_quality.run(a.location, a.start_year, a.end_year)
    elif a.cmd == "air": r = air_quality.run(a.location, a.start_date, a.end_date)
    elif a.cmd == "weather": r = weather.run(a.location)
    elif a.cmd == "business": r = business_location.run(a.location, a.business_type, a.keyword, a.radius)
    elif a.cmd == "animation": r = animation.run(a.location, a.start_year, a.end_year, a.start_month, a.end_month, a.fps)
    print(json.dumps(r, indent=2, default=str))


if __name__ == "__main__":
    main()
