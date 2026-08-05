#!/usr/bin/env python3
"""
plot_maker.py — statistics + publication figures from a claims_runner run.

Reads a run's results.csv (and results.jsonl if present), computes every statistic
used in the paper, and writes a set of figures plus stats.json and stats.tex.

Usage
-----
    python plot_maker.py                         # newest outputs/claims_run_* under the repo
    python plot_maker.py outputs/claims_run_<ts> # a specific run directory
    python plot_maker.py path/to/results.csv     # a specific results file
    python plot_maker.py <run> --out images --formats png,pdf --dpi 300
    python plot_maker.py <run> --year 2023               # year-tagged filenames + titles + stats

Outputs (default: <run>/images/)
    verdict_overall.*          donut of corroborated / contradicted / under-determined
    verdict_by_feature.*       stacked bar of verdicts per observable feature
    corroboration_by_feature.* %-corroborated per feature (sorted)
    verdict_by_verifiability.* verdicts vs the a-priori Sentinel-2 verifiability rating
    tool_coverage.*            applicable vs succeeded, per tool
    corpus_composition.*       feature / verifiability / coordinate-precision counts
    coverage_failures.*        run status + failure-mode breakdown
    ndvi_change_hist.*         distribution of NDVI change, coloured by verdict
    claims_geography.*         lon/lat scatter of analysed claims, coloured by verdict
    stats.json                 all computed numbers (machine-readable)
    stats.tex                  \newcommand macros for the paper (\input-able)
"""
from __future__ import annotations
import argparse
import csv
import glob
import json
import os
import sys
from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

# ---- consistent styling / palette --------------------------------------------
C_TRUE, C_FALSE, C_UNC = "#2e8b57", "#c0392b", "#9aa0a6"   # corroborated / contradicted / under-determined
VERDICT_ORDER = ["TRUE", "FALSE", "UNCERTAIN"]
YEAR = None  # set in main() from --year: suffixes filenames + labels titles
VERDICT_LABEL = {"TRUE": "Corroborated", "FALSE": "Contradicted", "UNCERTAIN": "Under-determined"}
VERDICT_COLOR = {"TRUE": C_TRUE, "FALSE": C_FALSE, "UNCERTAIN": C_UNC}
FEATURE_LABEL = {"restoration": "Ecological restoration", "reforestation": "Reforestation",
                 "other": "Other built", "solar_farm": "Solar farm", "wind_farm": "Wind farm"}
FEATURE_COLOR = {"solar_farm": "#f1a340", "restoration": "#1b7837", "reforestation": "#7fbf7b",
                 "wind_farm": "#4393c3", "other": "#999999"}
VERIF_ORDER = ["high", "medium", "low"]
PREC_ORDER = ["good", "approx (region/centroid)", "not found", "no location"]
PREC_LABEL = {"good": "Good (precise)", "approx (region/centroid)": "Approx. centroid",
              "not found": "Coords not found", "no location": "No location"}

plt.rcParams.update({
    "figure.dpi": 110, "font.size": 11, "axes.titlesize": 12, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.25, "axes.axisbelow": True,
})


# ---- data loading ------------------------------------------------------------
def resolve_inputs(arg):
    """Return (csv_path, jsonl_path_or_None, run_dir)."""
    if arg and arg.lower().endswith(".csv"):
        return arg, None, os.path.dirname(os.path.abspath(arg))
    run = arg
    if not run:
        cands = sorted(glob.glob(os.path.join(HERE, "outputs", "claims_run_*")))
        if not cands:
            sys.exit("No run given and no outputs/claims_run_* found.")
        run = cands[-1]
        print(f"[plot_maker] no run given; using newest: {run}")
    csv_path = os.path.join(run, "results.csv")
    if not os.path.exists(csv_path):
        sys.exit(f"results.csv not found in {run}")
    jl = os.path.join(run, "results.jsonl")
    return csv_path, (jl if os.path.exists(jl) else None), run


def load_rows(path):
    try:
        csv.field_size_limit(10_000_000)
    except OverflowError:
        csv.field_size_limit(2**31 - 1)
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def categorise_failure(msg):
    m = (msg or "").lower()
    if "no clear" in m or "no scene" in m or "scenes for" in m:
        return "No cloud-free scenes"
    if "geocode" in m:
        return "Geocoding failed"
    if "429" in m or "too many" in m:
        return "Rate-limited (HTTP 429)"
    if "timeout" in m or "timed out" in m or "urlopen" in m:
        return "Network / timeout"
    if "authenticate" in m or "ee" in m:
        return "Earth Engine / auth"
    return "Other"


# ---- statistics --------------------------------------------------------------
def compute_stats(rows, jsonl_path):
    N = len(rows)
    status = Counter(r["status"] for r in rows)
    analysed = [r for r in rows if r["claim_true"] in VERDICT_ORDER]
    verdict = Counter(r["claim_true"] for r in analysed)

    by_feature = {}
    for f in FEATURE_LABEL:
        sub = [r for r in analysed if r["observable_feature"] == f]
        c = Counter(r["claim_true"] for r in sub)
        n = len(sub)
        by_feature[f] = {"n": n, "TRUE": c["TRUE"], "FALSE": c["FALSE"], "UNCERTAIN": c["UNCERTAIN"],
                         "pct_true": (100 * c["TRUE"] / n) if n else 0.0}

    by_verif = {}
    for v in VERIF_ORDER:
        sub = [r for r in analysed if r["sentinel2_verifiability"] == v]
        c = Counter(r["claim_true"] for r in sub)
        n = len(sub)
        by_verif[v] = {"n": n, "TRUE": c["TRUE"], "FALSE": c["FALSE"], "UNCERTAIN": c["UNCERTAIN"],
                       "decisive_pct": (100 * (c["TRUE"] + c["FALSE"]) / n) if n else 0.0}

    corpus = {
        "feature": Counter(r["observable_feature"] for r in rows),
        "verifiability": Counter(r["sentinel2_verifiability"] for r in rows),
        "precision": Counter(r["coord_precision"] for r in rows),
    }

    plan, ok = Counter(), Counter()
    for r in rows:
        for t in (r["tools_run"] or "").split("+"):
            if t:
                plan[t] += 1
        for t in (r["tools_ok"] or "").split("+"):
            if t:
                ok[t] += 1

    changes = {v: [c for c in (_f(r["change"]) for r in analysed if r["claim_true"] == v) if c is not None]
               for v in VERDICT_ORDER}

    geo = [(_f(r["lon"]), _f(r["lat"]), r["claim_true"]) for r in analysed]
    geo = [(x, y, v) for (x, y, v) in geo if x is not None and y is not None]

    # failure modes (need jsonl for the NDVI error reason)
    fail = Counter()
    if jsonl_path:
        for line in open(jsonl_path, encoding="utf-8"):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("status") == "skipped_no_location":
                fail["No resolvable location"] += 1
            elif r.get("status") == "error":
                reasons = {categorise_failure(a.get("error")) for a in r.get("analyses", []) if a.get("error")}
                fail[sorted(reasons)[0] if reasons else "Other"] += 1
    else:
        fail["Skipped (no location)"] = status.get("skipped_no_location", 0)
        fail["Failed (all tools)"] = status.get("error", 0)

    return dict(N=N, status=status, analysed=len(analysed), verdict=verdict,
                by_feature=by_feature, by_verif=by_verif, corpus=corpus,
                plan=plan, ok=ok, changes=changes, geo=geo, fail=fail)


# ---- figure helpers ----------------------------------------------------------
def save(fig, name, outdir, formats, dpi):
    if YEAR:
        name = f"{name}_{YEAR}"
        sup = fig._suptitle.get_text() if getattr(fig, "_suptitle", None) else ""
        if sup:
            fig.suptitle(f"{sup} ({YEAR})")
        elif fig.axes and fig.axes[0].get_title():
            fig.axes[0].set_title(f"{fig.axes[0].get_title()} ({YEAR})")
    paths = []
    for ext in formats:
        p = os.path.join(outdir, f"{name}.{ext}")
        fig.savefig(p, dpi=dpi, bbox_inches="tight")
        paths.append(p)
    plt.close(fig)
    return paths


def fig_verdict_overall(s, outdir, fmt, dpi):
    vals = [s["verdict"][v] for v in VERDICT_ORDER]
    cols = [VERDICT_COLOR[v] for v in VERDICT_ORDER]
    labs = [f"{VERDICT_LABEL[v]}\n{s['verdict'][v]} ({100*s['verdict'][v]/s['analysed']:.1f}%)" for v in VERDICT_ORDER]
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.pie(vals, colors=cols, labels=labs, startangle=90, counterclock=False,
           wedgeprops=dict(width=0.42, edgecolor="white"))
    ax.set_title(f"Automated verdicts (n = {s['analysed']:,} analysed claims)")
    ax.text(0, 0, f"{s['analysed']:,}\nclaims", ha="center", va="center", fontsize=13, fontweight="bold")
    return save(fig, "verdict_overall", outdir, fmt, dpi)


def fig_verdict_by_feature(s, outdir, fmt, dpi):
    feats = sorted(FEATURE_LABEL, key=lambda f: s["by_feature"][f]["pct_true"], reverse=True)
    y = np.arange(len(feats))
    T = np.array([s["by_feature"][f]["TRUE"] for f in feats])
    F = np.array([s["by_feature"][f]["FALSE"] for f in feats])
    U = np.array([s["by_feature"][f]["UNCERTAIN"] for f in feats])
    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.barh(y, T, color=C_TRUE, label="Corroborated")
    ax.barh(y, F, left=T, color=C_FALSE, label="Contradicted")
    ax.barh(y, U, left=T + F, color=C_UNC, label="Under-determined")
    ax.set_yticks(y, [FEATURE_LABEL[f] for f in feats])
    ax.invert_yaxis()
    ax.set_xlabel("Number of claims")
    ax.set_title("Verdicts by observable feature")
    for i, f in enumerate(feats):
        tot = s["by_feature"][f]["n"]
        ax.text(tot + max(T + F + U) * 0.01, i, f"n={tot}  ({s['by_feature'][f]['pct_true']:.0f}% corrob.)",
                va="center", fontsize=9)
    ax.legend(loc="lower right", frameon=False)
    ax.margins(x=0.18)
    return save(fig, "verdict_by_feature", outdir, fmt, dpi)


def fig_corroboration_by_feature(s, outdir, fmt, dpi):
    feats = sorted(FEATURE_LABEL, key=lambda f: s["by_feature"][f]["pct_true"], reverse=True)
    vals = [s["by_feature"][f]["pct_true"] for f in feats]
    cols = [FEATURE_COLOR[f] for f in feats]
    fig, ax = plt.subplots(figsize=(8, 4.4))
    bars = ax.bar([FEATURE_LABEL[f] for f in feats], vals, color=cols)
    ax.bar_label(bars, fmt="%.1f%%", padding=3, fontweight="bold")
    ax.set_ylabel("Corroborated (% of analysed)")
    ax.set_title("Corroboration rate by claim type")
    ax.set_ylim(0, max(vals) * 1.25)
    ax.tick_params(axis="x", rotation=15)
    return save(fig, "corroboration_by_feature", outdir, fmt, dpi)


def fig_verdict_by_verifiability(s, outdir, fmt, dpi):
    labs = VERIF_ORDER
    x = np.arange(len(labs))
    T = np.array([s["by_verif"][v]["TRUE"] for v in labs])
    F = np.array([s["by_verif"][v]["FALSE"] for v in labs])
    U = np.array([s["by_verif"][v]["UNCERTAIN"] for v in labs])
    fig, ax = plt.subplots(figsize=(7, 4.6))
    ax.bar(x, T, color=C_TRUE, label="Corroborated")
    ax.bar(x, F, bottom=T, color=C_FALSE, label="Contradicted")
    ax.bar(x, U, bottom=T + F, color=C_UNC, label="Under-determined")
    ax.set_xticks(x, [f"{v.capitalize()}\n(n={s['by_verif'][v]['n']})" for v in labs])
    ax.set_ylabel("Number of claims")
    ax.set_title("Verdicts vs. a-priori Sentinel-2 verifiability")
    for i, v in enumerate(labs):
        ax.text(i, (T + F + U)[i] + max(T + F + U) * 0.02,
                f"{s['by_verif'][v]['decisive_pct']:.1f}% decisive", ha="center", fontsize=9, fontweight="bold")
    ax.legend(frameon=False)
    ax.margins(y=0.12)
    return save(fig, "verdict_by_verifiability", outdir, fmt, dpi)


def fig_tool_coverage(s, outdir, fmt, dpi):
    tools = ["ndvi", "animation", "water_quality", "air_quality"]
    labs = ["NDVI\n(verdict)", "Time-lapse", "Water quality", "Air quality"]
    plan = np.array([s["plan"][t] for t in tools])
    ok = np.array([s["ok"][t] for t in tools])
    x = np.arange(len(tools)); w = 0.4
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ax.bar(x - w/2, plan, w, color="#cfd8dc", label="Applicable")
    ax.bar(x + w/2, ok, w, color="#37718e", label="Succeeded")
    ax.set_xticks(x, labs)
    ax.set_ylabel("Number of claims")
    ax.set_title("Per-tool coverage (applicable vs. succeeded)")
    for i in range(len(tools)):
        rate = 100 * ok[i] / plan[i] if plan[i] else 0
        ax.text(x[i] + w/2, ok[i] + max(plan) * 0.02, f"{rate:.0f}%", ha="center", fontsize=9, fontweight="bold")
    ax.legend(frameon=False)
    ax.margins(y=0.12)
    return save(fig, "tool_coverage", outdir, fmt, dpi)


def fig_corpus_composition(s, outdir, fmt, dpi):
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2))
    # feature
    feats = sorted(FEATURE_LABEL, key=lambda f: s["corpus"]["feature"][f], reverse=True)
    axes[0].bar([FEATURE_LABEL[f] for f in feats], [s["corpus"]["feature"][f] for f in feats],
                color=[FEATURE_COLOR[f] for f in feats])
    axes[0].set_title("By observable feature"); axes[0].tick_params(axis="x", rotation=25)
    # verifiability
    axes[1].bar([v.capitalize() for v in VERIF_ORDER], [s["corpus"]["verifiability"][v] for v in VERIF_ORDER],
                color=["#1a9850", "#fee08b", "#d73027"])
    axes[1].set_title("By Sentinel-2 verifiability")
    # precision
    precs = [p for p in PREC_ORDER if s["corpus"]["precision"].get(p)]
    axes[2].bar([PREC_LABEL[p] for p in precs], [s["corpus"]["precision"][p] for p in precs], color="#6a51a3")
    axes[2].set_title("By coordinate precision"); axes[2].tick_params(axis="x", rotation=25)
    for ax in axes:
        ax.set_ylabel("Claims")
        ax.bar_label(ax.containers[0], padding=2, fontsize=8)
    fig.suptitle(f"Corpus composition (N = {s['N']:,} claims)", fontsize=13, fontweight="bold")
    fig.tight_layout()
    return save(fig, "corpus_composition", outdir, fmt, dpi)


def fig_coverage_failures(s, outdir, fmt, dpi):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.4))
    # status
    order = ["completed", "error", "skipped_no_location"]
    names = ["Completed", "Failed (all tools)", "Skipped (no location)"]
    vals = [s["status"].get(k, 0) for k in order]
    cols = ["#2e8b57", "#c0392b", "#9aa0a6"]
    b = ax1.bar(names, vals, color=cols)
    ax1.bar_label(b, fmt="%d", padding=3, fontweight="bold")
    ax1.set_title(f"Run status (N = {s['N']:,})"); ax1.set_ylabel("Claims"); ax1.tick_params(axis="x", rotation=12)
    ax1.margins(y=0.15)
    # failure modes
    items = sorted(s["fail"].items(), key=lambda kv: kv[1], reverse=True)
    items = [(k, v) for k, v in items if v]
    if items:
        labels, counts = zip(*items)
        yb = ax2.barh(range(len(labels)), counts, color="#c0392b")
        ax2.set_yticks(range(len(labels)), labels); ax2.invert_yaxis()
        ax2.bar_label(yb, padding=3, fontweight="bold")
        ax2.margins(x=0.15)
    ax2.set_title("Failure modes"); ax2.set_xlabel("Claims")
    fig.tight_layout()
    return save(fig, "coverage_failures", outdir, fmt, dpi)


def fig_ndvi_change_hist(s, outdir, fmt, dpi):
    data = [s["changes"][v] for v in VERDICT_ORDER]
    cols = [VERDICT_COLOR[v] for v in VERDICT_ORDER]
    labs = [VERDICT_LABEL[v] for v in VERDICT_ORDER]
    allv = [x for d in data for x in d]
    if not allv:
        return []
    lo, hi = max(-0.6, min(allv)), min(0.6, max(allv))
    bins = np.linspace(lo, hi, 49)
    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.hist(data, bins=bins, stacked=True, color=cols, label=labs, edgecolor="white", linewidth=0.2)
    ax.axvspan(-0.02, 0.02, color="0.5", alpha=0.15, label="Inconclusive band (±0.02)")
    ax.axvline(0, color="k", lw=0.8)
    ax.set_xlabel("NDVI change, 2022 → 2025 (mean over site)")
    ax.set_ylabel("Number of claims")
    ax.set_title("Distribution of land-cover change, coloured by verdict")
    ax.legend(frameon=False)
    return save(fig, "ndvi_change_hist", outdir, fmt, dpi)


def fig_claims_geography(s, outdir, fmt, dpi):
    if not s["geo"]:
        return []
    fig, ax = plt.subplots(figsize=(11, 5.6))
    for v in VERDICT_ORDER:
        pts = [(x, y) for (x, y, vv) in s["geo"] if vv == v]
        if pts:
            xs, ys = zip(*pts)
            ax.scatter(xs, ys, s=14, c=VERDICT_COLOR[v], alpha=0.6, edgecolors="none", label=VERDICT_LABEL[v])
    ax.set_xlabel("Longitude"); ax.set_ylabel("Latitude")
    ax.set_title(f"Geographic distribution of analysed claims (n = {len(s['geo']):,})")
    ax.set_aspect("equal", adjustable="datalim")
    ax.grid(True, alpha=0.3)
    ax.legend(frameon=False, loc="lower left")
    return save(fig, "claims_geography", outdir, fmt, dpi)


# ---- machine-readable + LaTeX outputs ----------------------------------------
def write_stats_json(s, path):
    out = {
        "n_claims": s["N"], "status": dict(s["status"]), "analysed": s["analysed"],
        "verdict": dict(s["verdict"]),
        "verdict_pct": {v: round(100 * s["verdict"][v] / s["analysed"], 1) for v in VERDICT_ORDER},
        "by_feature": s["by_feature"], "by_verifiability": s["by_verif"],
        "corpus": {k: dict(v) for k, v in s["corpus"].items()},
        "tool_planned": dict(s["plan"]), "tool_succeeded": dict(s["ok"]),
        "failure_modes": dict(s["fail"]),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=str)


def write_stats_tex(s, path, mac=""):
    p = lambda v: 100 * s["verdict"][v] / s["analysed"]
    bf = s["by_feature"]
    def nc(name, val):
        return f"\\newcommand{{\\stat{name}{mac}}}{{{val}}}"
    lines = [
        f"% Auto-generated by plot_maker.py (year tag: {mac or 'none'}).",
        nc("Nclaims", f"{s['N']:,}".replace(",", "{,}")),
        nc("Nanalysed", f"{s['analysed']:,}".replace(",", "{,}")),
        nc("Ncompleted", f"{s['status'].get('completed',0):,}".replace(",", "{,}")),
        nc("PctCompleted", f"{100*s['status'].get('completed',0)/s['N']:.1f}\\%"),
        nc("PctTrue", f"{p('TRUE'):.1f}\\%"),
        nc("PctFalse", f"{p('FALSE'):.1f}\\%"),
        nc("PctUncertain", f"{p('UNCERTAIN'):.1f}\\%"),
        nc("PctRestoration", f"{bf['restoration']['pct_true']:.1f}\\%"),
        nc("PctReforestation", f"{bf['reforestation']['pct_true']:.1f}\\%"),
        nc("PctSolar", f"{bf['solar_farm']['pct_true']:.1f}\\%"),
        nc("PctWind", f"{bf['wind_farm']['pct_true']:.1f}\\%"),
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ---- main --------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Make statistics + figures from a claims_runner run.")
    ap.add_argument("run", nargs="?", default=None, help="run dir, results.csv, or omit for newest run")
    ap.add_argument("--out", default=None, help="output dir for figures (default: <run>/images)")
    ap.add_argument("--formats", default="png,pdf", help="comma list, e.g. png,pdf (default png,pdf)")
    ap.add_argument("--dpi", type=int, default=300, help="raster DPI (default 300)")
    ap.add_argument("--year", default=None, help="year label: suffixes filenames + titles + stats (e.g. 2023)")
    args = ap.parse_args()
    global YEAR
    YEAR = args.year

    csv_path, jsonl_path, run_dir = resolve_inputs(args.run)
    outdir = args.out or os.path.join(run_dir, "images")
    os.makedirs(outdir, exist_ok=True)
    fmt = [x.strip() for x in args.formats.split(",") if x.strip()]

    rows = load_rows(csv_path)
    s = compute_stats(rows, jsonl_path)
    print(f"[plot_maker] {csv_path}: {s['N']:,} claims, {s['analysed']:,} analysed "
          f"(TRUE {s['verdict']['TRUE']}, FALSE {s['verdict']['FALSE']}, UNCERTAIN {s['verdict']['UNCERTAIN']})")

    made = []
    for fn in (fig_verdict_overall, fig_verdict_by_feature, fig_corroboration_by_feature,
               fig_verdict_by_verifiability, fig_tool_coverage, fig_corpus_composition,
               fig_coverage_failures, fig_ndvi_change_hist, fig_claims_geography):
        made += fn(s, outdir, fmt, args.dpi)

    ytag = {"2023": "TwentyThree", "2024": "TwentyFour", "2025": "TwentyFive"}.get(str(YEAR), "")
    sfx = f"_{YEAR}" if YEAR else ""
    write_stats_json(s, os.path.join(outdir, f"stats{sfx}.json"))
    write_stats_tex(s, os.path.join(outdir, f"stats{sfx}.tex"), ytag)
    print(f"[plot_maker] wrote {len(made)} figure files + stats.json + stats.tex to {outdir}")
    for p in made:
        if p.endswith(".png"):
            print("   ", os.path.basename(p))


if __name__ == "__main__":
    main()
