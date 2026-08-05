#!/usr/bin/env python3
"""
claims_runner.py — batch-verify the 2024 sustainability claims with the FULL LLEO toolset.

For every row in the claims CSV it routes the claim to *every applicable* Earth-observation
tool, runs them, and saves a TRUE/FALSE verdict plus each tool's maps / charts / GIF per claim.
This mirrors the per-row `lleo_question_short` / `lleo_question_long` prompts in the CSV.

Which tools run, and when
-------------------------
  lleo_ndvi          ALWAYS   — vegetation / land-cover change (2022 vs 2025). Drives the verdict.
  lleo_water_quality  if the claim text mentions water / wetland — WQI snapshot (supporting).
  lleo_air_quality    if the claim text mentions emissions / air — pollutant levels (supporting).
  lleo_animation     ALWAYS unless --no-animation — Sentinel-2 monthly timelapse GIF (visual).
  lleo_weather / lleo_business   OFF unless --with-context — site context only, never a verdict.

The binary verdict (claim_true = TRUE / FALSE / UNCERTAIN) comes from NDVI land-cover change —
the one tool that gives a sound before/after signal for these land-surface claims. Water, air
and animation attach as corroborating evidence; weather/business are pure context.

Usage
-----
    python claims_runner.py --dry-run            # plan only, no Earth Engine (shows tool routing)
    python claims_runner.py --dry-run --10       # plan the first 10
    python claims_runner.py --10                 # REAL run, first 10, every applicable tool
    python claims_runner.py --10 --no-animation  # skip the slow timelapse
    python claims_runner.py                      # REAL run, ALL rows, every applicable tool
    python claims_runner.py --feature solar_farm --no-animation
    python claims_runner.py --with-context       # also weather + nearby businesses
    python claims_runner.py --resume outputs/claims_run_<ts>

WARNING: animation is slow (minutes per claim, area capped at 50x50 km). A full 1,245-row run
WITH animation is impractical — use --no-animation for big runs, and reserve timelapses for a
small --limit / --NN selection.

Each run writes to:  outputs/claims_run_<timestamp>/
    results.csv                    one row per claim (TRUE/FALSE verdict + per-tool summaries), live
    results.jsonl                  full nested detail per claim (appended live -> resumable)
    claims/<id>_<slug>/            per claim: ndvi_map.html, ndvi_chart.png, water_*, air_*,
                                   animation.gif, answer.md   (real runs only)
"""
from __future__ import annotations
import argparse
import csv
import datetime
import json
import os
import re
import shutil
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)  # so `from tools import ...` / `from core import ...` work

DEFAULT_CSV = os.path.join(HERE, "claims_2023.csv")

# Load the repo .env up-front so credentials resolve no matter where you launch from.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(HERE, ".env"))
except Exception:
    pass

# observable_feature buckets. Vegetation features should green up if the claim is true;
# built-infrastructure features convert land (usually vegetation loss).
VEG_FEATURES = {"reforestation", "restoration"}
BUILT_FEATURES = {"solar_farm", "wind_farm", "other"}

# Keyword tests that decide whether the water / air tools also apply to a claim.
WATER_KW = re.compile(r"\b(water|wastewater|effluent|wetland|river|lake|reservoir|"
                      r"desalinat|ocean|marine|mangrove|coast|lagoon|estuar|aquifer)\b", re.I)
AIR_KW = re.compile(r"\b(emission|emissions|co2|carbon|n2o|nox|no2|so2|pm2|pm10|"
                    r"methane|ghg|air quality|air-quality|pollut|smog|particulate)\b", re.I)

# Ordering used by the --min-precision filter.
PRECISION_ORDER = {"no location": 0, "not found": 1, "approx (region/centroid)": 2, "good": 3}


# --------------------------------------------------------------------------- helpers
def load_rows(path: str) -> list[dict]:
    try:
        csv.field_size_limit(10_000_000)  # the claim / question columns are long
    except OverflowError:
        csv.field_size_limit(2**31 - 1)
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def slugify(s: str, n: int = 40) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (s or "").strip()).strip("-").lower()
    return s[:n] or "claim"


def parse_coord(v):
    v = (v or "").strip()
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def passes_filters(row: dict, args) -> bool:
    if args.feature and args.feature.lower() not in (row.get("observable_feature") or "").lower():
        return False
    if args.verifiability and (row.get("sentinel2_verifiability") or "").strip().lower() != args.verifiability.lower():
        return False
    if args.company and args.company.lower() not in (row.get("company") or "").lower():
        return False
    if args.min_precision:
        want = {"approx": 2, "good": 3}.get(args.min_precision.lower(), 0)
        have = PRECISION_ORDER.get((row.get("coord_precision") or "").strip().lower(), 0)
        if have < want:
            return False
    if args.skip_no_coords and (parse_coord(row.get("lat")) is None or parse_coord(row.get("long")) is None):
        return False
    return True


def plan_tools(row: dict, args) -> list[str]:
    """Which LLEO tools apply to this claim. NDVI always (the verdict driver); water/air
    when the claim mentions them; animation unless disabled; context only on request."""
    text = ((row.get("claim") or "") + " " + (row.get("lleo_question_long") or "")).lower()
    tools = ["lleo_ndvi"]
    if not args.no_water and WATER_KW.search(text):
        tools.append("lleo_water_quality")
    if not args.no_air and AIR_KW.search(text):
        tools.append("lleo_air_quality")
    if not args.no_animation:
        tools.append("lleo_animation")
    if args.with_context:
        tools += ["lleo_weather", "lleo_business"]
    return tools


def _fmt(v, spec="{:.3f}"):
    return spec.format(v) if isinstance(v, (int, float)) else "n/a"


# --------------------------------------------------------- per-tool verdict / summaries
def interpret_ndvi(feature: str, data: dict) -> tuple[str, str, str]:
    """NDVI result -> (claim_true, short, long), aware of vegetation gain vs. new build."""
    feat = (feature or "").lower()
    change = data.get("change")
    trend = data.get("trend")
    m0, m1 = data.get("mean_start"), data.get("mean_end")
    sy, ey = data.get("start_year"), data.get("end_year")
    cps = data.get("class_pct_start") or [None, None, None, None]
    cpe = data.get("class_pct_end") or [None, None, None, None]
    dense0, dense1 = cps[3], cpe[3]
    scenes = data.get("scenes") or [None, None]
    n0, n1 = scenes[0], scenes[1]
    is_veg = feat in VEG_FEATURES

    if change is None:
        verdict = "INCONCLUSIVE - no NDVI change could be computed"
    elif is_veg:
        if change > 0.02:
            verdict = "SUPPORTED - vegetation increased (greening), consistent with a reforestation/restoration claim"
        elif change < -0.02:
            verdict = "NOT SUPPORTED - vegetation decreased (browning) over the period"
        else:
            verdict = "INCONCLUSIVE - no material vegetation change detected"
    else:  # built infrastructure: expect land conversion / vegetation loss
        dense_drop = (dense0 - dense1) if (dense0 is not None and dense1 is not None) else 0
        if change < -0.02:
            verdict = "SUPPORTED - land-cover change (vegetation loss / new built surface) consistent with new infrastructure"
        elif abs(change) <= 0.02 and dense_drop > 2:
            verdict = "PARTIALLY SUPPORTED - dense vegetation declined, consistent with construction"
        elif change > 0.02:
            verdict = "NOT CLEARLY SUPPORTED - the site greened rather than showing construction/conversion"
        else:
            verdict = "INCONCLUSIVE - no material land-cover change detected"

    headline = verdict.split(" - ")[0]
    hu = headline.upper()
    claim_true = "TRUE" if hu.startswith("SUPPORTED") else ("FALSE" if hu.startswith("NOT SUPPORTED") else "UNCERTAIN")
    short = (f"{headline}. NDVI {_fmt(m0)}->{_fmt(m1)} "
             f"({_fmt(change, '{:+.3f}')}, {trend}) over {sy}->{ey}.")
    long = (
        f"{verdict}. Mean NDVI moved from {_fmt(m0)} in {sy} to {_fmt(m1)} in {ey} "
        f"(change {_fmt(change, '{:+.3f}')}, classified '{trend}'). "
        f"Dense-vegetation cover went {_fmt(dense0, '{:.1f}')}% -> {_fmt(dense1, '{:.1f}')}% of the area, "
        f"based on {n0} clear Sentinel-2 scenes in {sy} and {n1} in {ey}. "
        f"NDVI detects physical land-cover change, not the specific attribute claimed "
        f"(e.g. 'electrified', 'renewable-powered') - treat it as corroborating evidence for "
        f"location and timing, not proof of the full claim."
    )
    return claim_true, short, long


def summarize_water(d: dict) -> str:
    return f"Water quality: WQI {d.get('wqi')}/100 ({d.get('wqi_class')})."


def summarize_air(d: dict, sy, ey) -> str:
    vals = [f"{k}={v['value']:.3g}{v['unit']}" for k, v in (d or {}).items()
            if isinstance(v, dict) and v.get("value") is not None]
    return "Air quality: " + (", ".join(vals) if vals else "no pollutant data") + f" ({sy}-{ey})."


def summarize_anim(d: dict) -> str:
    scenes = sum(d.get("scenes_per_month") or [])
    return f"Timelapse: {d.get('frames')} monthly frames, {scenes} scenes composited -> GIF."


# --------------------------------------------------------------------------- run one tool
def run_tool(tool: str, location: str, lat, lon, feature: str, args) -> dict:
    """Call one real LLEO tool and normalise the result to a common analysis dict."""
    sy, ey = args.start_year, args.end_year
    loc = location or (f"{lat},{lon}" if lat is not None and lon is not None else location)

    if tool == "lleo_ndvi":
        from tools import ndvi
        r = ndvi.run(loc, sy, ey, lat=lat, lon=lon, buffer_m=args.buffer)
        ct, short, long = interpret_ndvi(feature, r.get("data", {}))
        return {"tool": tool, "verdict": ct, "summary": short, "detail": long,
                "data": r.get("data", {}), "files": r.get("files", {})}

    if tool == "lleo_water_quality":
        from tools import water_quality
        r = water_quality.run(loc, sy, ey, lat=lat, lon=lon, buffer_m=args.buffer)
        d = r.get("data", {})
        return {"tool": tool, "verdict": None, "summary": summarize_water(d),
                "detail": r.get("summary", ""), "data": d, "files": r.get("files", {})}

    if tool == "lleo_air_quality":
        from tools import air_quality
        r = air_quality.run(loc, f"{sy}-01-01", f"{ey}-12-31", lat=lat, lon=lon)
        d = r.get("data", {})
        return {"tool": tool, "verdict": None, "summary": summarize_air(d, sy, ey),
                "detail": r.get("summary", ""), "data": d, "files": r.get("files", {})}

    if tool == "lleo_animation":
        from tools import animation
        r = animation.run(loc, sy, ey, lat=lat, lon=lon)
        d = r.get("data", {})
        return {"tool": tool, "verdict": None, "summary": summarize_anim(d),
                "detail": r.get("summary", ""), "data": d, "files": r.get("files", {})}

    if tool == "lleo_weather":
        from tools import weather
        r = weather.run(loc, lat=lat, lon=lon)
        return {"tool": tool, "verdict": None, "summary": r.get("summary", "weather"),
                "detail": r.get("summary", ""), "data": r.get("data", {}), "files": r.get("files", {})}

    if tool == "lleo_business":
        from tools import business_location
        r = business_location.run(loc)
        return {"tool": tool, "verdict": None, "summary": r.get("summary", "businesses"),
                "detail": r.get("summary", ""), "data": r.get("data", {}), "files": r.get("files", {})}

    raise ValueError(f"unknown tool {tool}")


def write_answer_md(path: str, rec: dict) -> None:
    L = [
        f"# Claim verification - row {rec['idx']}", "",
        f"**Company:** {rec['company']}",
        f"**Location:** {rec['location']}  ({rec['lat']}, {rec['lon']}; precision: {rec['coord_precision']})",
        f"**Observable feature:** {rec['observable_feature']}    **Verifiability:** {rec['sentinel2_verifiability']}",
        f"**Tools run:** {rec['tools_run']}    **Window:** {rec['start_year']}-{rec['end_year']}    **Status:** {rec['status']}",
        f"**Verdict (is the claim true?):** {rec.get('claim_true') or 'n/a'}", "",
        "## Claim", rec["claim"], "",
        "## Questions",
        f"- **Short:** {rec['lleo_question_short']}",
        f"- **Long:** {rec['lleo_question_long']}", "",
        "## Tool results",
    ]
    for a in rec.get("analyses", []):
        t = a.get("tool", "?").replace("lleo_", "")
        if a.get("error"):
            L += [f"### {t} - ERROR", a["error"], ""]
            continue
        L.append(f"### {t}" + (f" - verdict: {a['verdict']}" if a.get("verdict") else ""))
        L.append(a.get("summary", ""))
        if a.get("detail"):
            L += ["", a["detail"]]
        for key, p in (a.get("saved") or {}).items():
            L.append(f"- {key}: `{os.path.basename(p)}`")
        L.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))


# --------------------------------------------------------------------------- run one row
def run_row(idx: int, row: dict, args, claims_root: str) -> dict:
    company = (row.get("company") or "").strip()
    claim = (row.get("claim") or "").strip()
    location = (row.get("location") or "").strip()
    lat = parse_coord(row.get("lat"))
    lon = parse_coord(row.get("long"))
    feature = (row.get("observable_feature") or "").strip()
    planned = plan_tools(row, args)

    rec = {
        "idx": idx, "company": company, "claim": claim, "location": location,
        "lat": lat, "lon": lon, "coord_precision": (row.get("coord_precision") or "").strip(),
        "observable_feature": feature,
        "sentinel2_verifiability": (row.get("sentinel2_verifiability") or "").strip(),
        "tools_run": "+".join(t.replace("lleo_", "") for t in planned), "tools_ok": "",
        "start_year": args.start_year, "end_year": args.end_year,
        "lleo_question_short": (row.get("lleo_question_short") or "").strip(),
        "lleo_question_long": (row.get("lleo_question_long") or "").strip(),
        "status": "pending", "claim_true": "",
        "trend": None, "change": None, "mean_start": None, "mean_end": None,
        "ndvi_summary": "", "water_summary": "", "air_summary": "", "animation_summary": "",
        "short_answer": "", "long_answer": "", "claim_dir": "", "error": "", "analyses": [],
    }

    if lat is None and lon is None and not location:
        rec["status"] = "skipped_no_location"
        return rec

    if args.dry_run:
        rec["status"] = "planned"
        rec["short_answer"] = "would run: " + rec["tools_run"]
        return rec

    # ---- real run: every applicable tool, one bad tool never kills the claim ----------
    claim_dir = os.path.join(claims_root, f"{idx:04d}_{slugify(company + '-' + location)}")
    os.makedirs(claim_dir, exist_ok=True)
    rec["claim_dir"] = claim_dir
    analyses, ok = [], []
    col = {"lleo_ndvi": "ndvi_summary", "lleo_water_quality": "water_summary",
           "lleo_air_quality": "air_summary", "lleo_animation": "animation_summary"}
    for tool in planned:
        try:
            res = run_tool(tool, location, lat, lon, feature, args)
            prefix = tool.replace("lleo_", "")
            saved = {}
            for key, src in (res.get("files") or {}).items():
                if src and os.path.exists(src):
                    dst = os.path.join(claim_dir, f"{prefix}_{os.path.basename(src)}")
                    shutil.copy2(src, dst)
                    saved[key] = dst
            res["saved"] = saved
            analyses.append(res)
            ok.append(prefix)
            if tool in col:
                rec[col[tool]] = res["summary"]
            if tool == "lleo_ndvi":
                d = res["data"]
                rec.update({"claim_true": res["verdict"] or "UNCERTAIN",
                            "short_answer": res["summary"], "long_answer": res["detail"],
                            "trend": d.get("trend"), "change": d.get("change"),
                            "mean_start": d.get("mean_start"), "mean_end": d.get("mean_end")})
        except Exception as e:
            analyses.append({"tool": tool, "error": f"{type(e).__name__}: {e}"})

    rec["tools_ok"] = "+".join(ok)
    rec["analyses"] = analyses
    rec["status"] = "completed" if ok else "error"
    if not ok:
        rec["error"] = "all tools failed (see analyses / results.jsonl)"
    if not rec["short_answer"]:
        rec["short_answer"] = "; ".join(a.get("summary", "") for a in analyses if a.get("summary")) or rec["error"]
    write_answer_md(os.path.join(claim_dir, "answer.md"), rec)
    return rec


# --------------------------------------------------------------------------- preflight
def preflight_earth_engine() -> tuple[bool, str]:
    try:
        from core.earth_engine import ensure_ee
        ensure_ee()
        return True, "Earth Engine initialised."
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def _shorthand_limit(argv):
    """Allow `--N` (e.g. --10 or -10) as shorthand for `--limit N`. Returns (limit, cleaned)."""
    limit, cleaned = None, []
    for tok in argv:
        m = re.fullmatch(r"--?(\d+)", tok)
        if m:
            limit = int(m.group(1))
        else:
            cleaned.append(tok)
    return limit, cleaned


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(
        description="Batch-verify sustainability claims with the full LLEO toolset.",
        epilog="Shorthand: --N (e.g. --10) means --limit N. With no limit, ALL rows run.")
    ap.add_argument("csv", nargs="?", default=DEFAULT_CSV, help="claims CSV (default: claims_2024.csv)")
    ap.add_argument("--out", default=None, help="output directory (default: outputs/claims_run_<ts>)")
    ap.add_argument("--dry-run", action="store_true", help="plan only; no Earth Engine calls")
    ap.add_argument("--limit", type=int, default=None, help="process at most N rows")
    ap.add_argument("--feature", default=None, help="filter by observable_feature substring")
    ap.add_argument("--verifiability", default=None, help="filter by sentinel2_verifiability (low/medium/high)")
    ap.add_argument("--company", default=None, help="filter by company substring")
    ap.add_argument("--min-precision", default=None, choices=["approx", "good"], help="require coord precision")
    ap.add_argument("--skip-no-coords", action="store_true", help="skip rows without lat/long")
    ap.add_argument("--no-animation", action="store_true", help="skip the slow timelapse GIF")
    ap.add_argument("--no-water", action="store_true", help="skip water-quality even when applicable")
    ap.add_argument("--no-air", action="store_true", help="skip air-quality even when applicable")
    ap.add_argument("--with-context", action="store_true", help="also fetch weather + nearby businesses")
    ap.add_argument("--start-year", type=int, default=2022, help="comparison start year (default 2022)")
    ap.add_argument("--end-year", type=int, default=2025, help="comparison end year (default 2025)")
    ap.add_argument("--buffer", type=int, default=None, help="analysis buffer in metres (default: tool default)")
    ap.add_argument("--resume", default=None, metavar="DIR", help="continue a previous run directory")

    _short, _argv = _shorthand_limit(sys.argv[1:])
    args = ap.parse_args(_argv)
    if _short is not None:
        args.limit = _short

    if not os.path.exists(args.csv):
        sys.exit(f"CSV not found: {args.csv}")
    rows = load_rows(args.csv)

    selected = [(i, r) for i, r in enumerate(rows) if passes_filters(r, args)]
    if args.limit is not None:
        selected = selected[: args.limit]

    out_dir = args.resume or args.out or os.path.join(
        HERE, "outputs", "claims_run_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    claims_root = os.path.join(out_dir, "claims")
    os.makedirs(claims_root, exist_ok=True)
    jsonl_path = os.path.join(out_dir, "results.jsonl")
    csv_path = os.path.join(out_dir, "results.csv")

    done = set()
    if args.resume and os.path.exists(jsonl_path):
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    if r.get("status") not in (None, "error", "pending"):
                        done.add(r["idx"])
                except Exception:
                    pass
        print(f"[resume] {len(done)} rows already done in {out_dir}")

    mode = "DRY-RUN (planning, no Earth Engine)" if args.dry_run else "REAL run (every applicable tool)"
    print(f"[claims_runner] {mode}")
    print(f"[claims_runner] CSV={args.csv}  selected={len(selected)}/{len(rows)}  window={args.start_year}->{args.end_year}")
    print(f"[claims_runner] output -> {out_dir}")
    if not args.dry_run and not args.no_animation:
        print("[claims_runner] WARNING: animation is ON - minutes per claim. Use --no-animation for large runs.")

    if not args.dry_run:
        ok, msg = preflight_earth_engine()
        print(f"[preflight] {msg}")
        if not ok:
            print("[preflight] Earth Engine is unavailable here. Run on the machine that has the "
                  "service-account JSON + network access, or use --dry-run to preview the plan.")
            sys.exit(2)

    records = []
    counts = {}
    tool_tally = {}
    cols = ["idx", "company", "observable_feature", "sentinel2_verifiability", "location",
            "lat", "lon", "coord_precision", "tools_run", "tools_ok", "start_year", "end_year",
            "status", "claim_true", "trend", "change", "mean_start", "mean_end",
            "ndvi_summary", "water_summary", "air_summary", "animation_summary",
            "short_answer", "long_answer", "claim_dir", "error", "claim",
            "lleo_question_short", "lleo_question_long"]
    csv_new = not (args.resume and os.path.exists(csv_path))
    with open(jsonl_path, "a", encoding="utf-8") as jl, \
         open(csv_path, "a" if args.resume else "w", newline="", encoding="utf-8") as cf:
        writer = csv.DictWriter(cf, fieldnames=cols, extrasaction="ignore")
        if csv_new:
            writer.writeheader(); cf.flush()
        for n, (idx, row) in enumerate(selected, 1):
            if idx in done:
                continue
            rec = run_row(idx, row, args, claims_root)
            records.append(rec)
            jl.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n"); jl.flush()
            writer.writerow(rec); cf.flush()
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
            for t in rec["tools_run"].split("+"):
                if t:
                    tool_tally[t] = tool_tally.get(t, 0) + 1
            verdict = rec.get("claim_true") or "-"
            info = rec["tools_run"] if args.dry_run else (rec["tools_ok"] or rec["status"])
            extra = (rec.get("short_answer") or rec.get("error") or "")[:42]
            print(f"  [{n}/{len(selected)}] row {idx} {rec['company'][:22]:<22} {rec['status'].upper():<10} {verdict:<9} [{info}] {extra}")

    print("\n[claims_runner] done. status summary:")
    for k, v in counts.items():
        if v:
            print(f"    {k:<20} {v}")
    if tool_tally:
        print("    tool routing:   " + "  ".join(f"{k}={v}" for k, v in tool_tally.items()))
    _vt = {}
    for _r in records:
        if _r.get("claim_true"):
            _vt[_r["claim_true"]] = _vt.get(_r["claim_true"], 0) + 1
    if _vt:
        print("    verdict tally:  " + "  ".join(f"{k}={v}" for k, v in _vt.items()))
    print(f"[claims_runner] results.csv   -> {csv_path}")
    print(f"[claims_runner] results.jsonl -> {jsonl_path}")
    if not args.dry_run:
        print(f"[claims_runner] per-claim outputs -> {claims_root}/<id>_<slug>/")


if __name__ == "__main__":
    main()
