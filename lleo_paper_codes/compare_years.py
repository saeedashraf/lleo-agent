#!/usr/bin/env python3
"""
compare_years.py — cross-year comparison of LLEO claim-verification runs (2023/2024/2025).

Reads each year's stats.json (written by plot_maker.py) and produces side-by-side
comparison figures, a LaTeX comparison table, cross-year \newcommand macros, and a
markdown summary.

Usage
-----
    python compare_years.py 2023=<run_or_stats> 2024=<run_or_stats> 2025=<run_or_stats>
    python compare_years.py                      # use the built-in default run paths
    python compare_years.py ... --out images     # change output directory

For each YEAR=PATH, PATH may be a run directory (we look for images/stats_<year>.json
then images/stats.json) or a stats JSON file directly.

Outputs (default: outputs/comparison/)
    compare_verdict_mix.*              100%-stacked verdict mix per year
    compare_corroboration_trend.*      corroborated / contradicted / decisive vs. year
    compare_corroboration_by_feature.* %-corroborated per feature, grouped by year
    compare_decisive_by_verifiability.* decisive-rate per verifiability tier, by year
    compare_corpus_size.*              claims analysed per year
    comparison_table.tex               ready-to-include LaTeX table
    comparison_stats.tex               cross-year \newcommand macros
    comparison.md                      human-readable summary
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULTS = {
    "2023": "outputs/claims_run_20260626_140140_055798",
    "2024": "outputs/claims_run_20260620_025010_557572",
    "2025": "outputs/claims_run_20260630_140828_322445",
}
YEAR_COLOR = {"2023": "#4c72b0", "2024": "#55a868", "2025": "#c44e52"}
C_TRUE, C_FALSE, C_UNC = "#2e8b57", "#c0392b", "#9aa0a6"
FEATURES = ["restoration", "reforestation", "other", "solar_farm", "wind_farm"]
FEATURE_LABEL = {"restoration": "Ecological\nrestoration", "reforestation": "Reforestation",
                 "other": "Other built", "solar_farm": "Solar farm", "wind_farm": "Wind farm"}
VERIF = ["high", "medium", "low"]
YEARWORD = {"2023": "TwentyThree", "2024": "TwentyFour", "2025": "TwentyFive"}

plt.rcParams.update({
    "figure.dpi": 110, "font.size": 11, "axes.titlesize": 12, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.25, "axes.axisbelow": True,
})


def resolve_stats(year, path):
    if path.lower().endswith(".json"):
        return path
    for c in (os.path.join(path, "images", f"stats_{year}.json"),
              os.path.join(path, "images", "stats.json"),
              os.path.join(path, f"stats_{year}.json"),
              os.path.join(path, "stats.json")):
        if os.path.exists(c):
            return c
    sys.exit(f"[compare_years] no stats json found for {year} under {path}")


def load(pairs):
    data = {}
    for tok in pairs:
        if "=" not in tok:
            sys.exit(f"expected YEAR=PATH, got {tok!r}")
        y, p = tok.split("=", 1)
        f = resolve_stats(y, p)
        data[y] = json.load(open(f, encoding="utf-8"))
        print(f"[compare_years] {y} <- {f}")
    return dict(sorted(data.items()))


def save(fig, name, outdir, formats, dpi):
    out = []
    for ext in formats:
        p = os.path.join(outdir, f"{name}.{ext}")
        fig.savefig(p, dpi=dpi, bbox_inches="tight")
        out.append(p)
    plt.close(fig)
    return out


# --------------------------------------------------------------------- figures
def fig_verdict_mix(D, outdir, fmt, dpi):
    years = list(D)
    x = np.arange(len(years))
    T = np.array([D[y]["verdict_pct"]["TRUE"] for y in years])
    F = np.array([D[y]["verdict_pct"]["FALSE"] for y in years])
    U = np.array([D[y]["verdict_pct"]["UNCERTAIN"] for y in years])
    fig, ax = plt.subplots(figsize=(7, 4.8))
    ax.bar(x, T, color=C_TRUE, label="Corroborated")
    ax.bar(x, F, bottom=T, color=C_FALSE, label="Contradicted")
    ax.bar(x, U, bottom=T + F, color=C_UNC, label="Under-determined")
    for i in range(len(years)):
        ax.text(i, T[i] / 2, f"{T[i]:.1f}%", ha="center", va="center", color="white", fontsize=9, fontweight="bold")
        ax.text(i, T[i] + F[i] / 2, f"{F[i]:.1f}%", ha="center", va="center", color="white", fontsize=8)
    ax.set_xticks(x, [f"{y}\n(n={D[y]['analysed']:,})" for y in years])
    ax.set_ylabel("Share of analysed claims (%)")
    ax.set_title("Verdict mix by year")
    ax.set_ylim(0, 100)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, frameon=False)
    return save(fig, "compare_verdict_mix", outdir, fmt, dpi)


def fig_trend(D, outdir, fmt, dpi):
    years = list(D)
    x = np.arange(len(years))
    T = [D[y]["verdict_pct"]["TRUE"] for y in years]
    F = [D[y]["verdict_pct"]["FALSE"] for y in years]
    dec = [t + f for t, f in zip(T, F)]
    fig, ax = plt.subplots(figsize=(7, 4.6))
    for vals, c, lab, m in [(T, C_TRUE, "Corroborated", "o"), (F, C_FALSE, "Contradicted", "s"),
                            (dec, "#374151", "Decisive (corrob.+contra.)", "^")]:
        ax.plot(x, vals, marker=m, color=c, lw=2, label=lab)
        for xi, v in zip(x, vals):
            ax.annotate(f"{v:.1f}%", (xi, v), textcoords="offset points", xytext=(0, 8),
                        ha="center", fontsize=9, color=c, fontweight="bold")
    ax.set_xticks(x, years)
    ax.set_ylabel("Share of analysed claims (%)")
    ax.set_title("Corroboration and contradiction rates by year")
    ax.set_ylim(0, max(dec) * 1.3)
    ax.legend(frameon=False)
    return save(fig, "compare_corroboration_trend", outdir, fmt, dpi)


def fig_by_feature(D, outdir, fmt, dpi):
    years = list(D)
    x = np.arange(len(FEATURES))
    w = 0.8 / len(years)
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for j, y in enumerate(years):
        vals = [D[y]["by_feature"].get(f, {}).get("pct_true", 0) for f in FEATURES]
        ns = [D[y]["by_feature"].get(f, {}).get("n", 0) for f in FEATURES]
        off = (j - (len(years) - 1) / 2) * w
        bars = ax.bar(x + off, vals, w, color=YEAR_COLOR.get(y, None), label=y)
        for xi, v, nn in zip(x + off, vals, ns):
            ax.text(xi, v + 1, f"{v:.0f}", ha="center", fontsize=7)
    ax.set_xticks(x, [FEATURE_LABEL[f] for f in FEATURES])
    ax.set_ylabel("Corroborated (% of analysed)")
    ax.set_title("Corroboration rate by feature, across years")
    ax.legend(title="Year", frameon=False)
    ax.margins(y=0.12)
    return save(fig, "compare_corroboration_by_feature", outdir, fmt, dpi)


def fig_by_verif(D, outdir, fmt, dpi):
    years = list(D)
    x = np.arange(len(VERIF))
    w = 0.8 / len(years)
    fig, ax = plt.subplots(figsize=(8, 4.6))
    for j, y in enumerate(years):
        vals = [D[y]["by_verifiability"].get(v, {}).get("decisive_pct", 0) for v in VERIF]
        off = (j - (len(years) - 1) / 2) * w
        bars = ax.bar(x + off, vals, w, color=YEAR_COLOR.get(y, None), label=y)
        ax.bar_label(bars, fmt="%.0f", padding=2, fontsize=7)
    ax.set_xticks(x, [v.capitalize() for v in VERIF])
    ax.set_xlabel("A-priori Sentinel-2 verifiability")
    ax.set_ylabel("Decisive verdicts (%)")
    ax.set_title("Decisive-verdict rate by verifiability, across years")
    ax.legend(title="Year", frameon=False)
    ax.margins(y=0.12)
    return save(fig, "compare_decisive_by_verifiability", outdir, fmt, dpi)


def fig_corpus_size(D, outdir, fmt, dpi):
    years = list(D)
    x = np.arange(len(years))
    n = [D[y]["n_claims"] for y in years]
    a = [D[y]["analysed"] for y in years]
    w = 0.38
    fig, ax = plt.subplots(figsize=(7, 4.4))
    b1 = ax.bar(x - w / 2, n, w, color="#cfd8dc", label="Total claims")
    b2 = ax.bar(x + w / 2, a, w, color=[YEAR_COLOR.get(y) for y in years], label="Analysed (NDVI ok)")
    ax.bar_label(b1, fmt="%d", padding=2, fontsize=8)
    ax.bar_label(b2, fmt="%d", padding=2, fontsize=8)
    ax.set_xticks(x, years)
    ax.set_ylabel("Number of claims")
    ax.set_title("Benchmark size by year")
    ax.legend(frameon=False)
    ax.margins(y=0.12)
    return save(fig, "compare_corpus_size", outdir, fmt, dpi)


# --------------------------------------------------------------- text outputs
def write_table_tex(D, path):
    years = list(D)
    cols = "l" + "r" * len(years)
    head = " & ".join(["Metric"] + years) + r" \\"
    def row(label, vals):
        return label + " & " + " & ".join(vals) + r" \\"
    L = [r"\begin{table}[t]", r"\centering\small", r"\begin{tabular}{" + cols + "}", r"\toprule", head, r"\midrule"]
    L.append(row("Claims", [f"{D[y]['n_claims']:,}".replace(",", "{,}") for y in years]))
    L.append(row("Analysed", [f"{D[y]['analysed']:,}".replace(",", "{,}") for y in years]))
    L.append(row("Corroborated (\\%)", [f"{D[y]['verdict_pct']['TRUE']:.1f}" for y in years]))
    L.append(row("Contradicted (\\%)", [f"{D[y]['verdict_pct']['FALSE']:.1f}" for y in years]))
    L.append(row("Under-determined (\\%)", [f"{D[y]['verdict_pct']['UNCERTAIN']:.1f}" for y in years]))
    L.append(r"\midrule")
    for f, lab in [("restoration", "Restoration corrob. (\\%)"), ("reforestation", "Reforestation corrob. (\\%)"),
                   ("solar_farm", "Solar corrob. (\\%)"), ("wind_farm", "Wind corrob. (\\%)")]:
        L.append(row(lab, [f"{D[y]['by_feature'].get(f, {}).get('pct_true', 0):.1f}" for y in years]))
    L += [r"\bottomrule", r"\end{tabular}",
          r"\caption{Cross-year comparison of LLEO claim verification (2023--2025).}",
          r"\label{tab:compare}", r"\end{table}", ""]
    open(path, "w", encoding="utf-8").write("\n".join(L))


def write_stats_tex(D, path):
    L = ["% Auto-generated by compare_years.py — cross-year macros."]
    for y in D:
        w = YEARWORD.get(y, y)
        vp = D[y]["verdict_pct"]
        L.append(f"\\newcommand{{\\cmpNclaims{w}}}{{{D[y]['n_claims']:,}}}".replace(",", "{,}"))
        L.append(f"\\newcommand{{\\cmpPctTrue{w}}}{{{vp['TRUE']:.1f}\\%}}")
        L.append(f"\\newcommand{{\\cmpPctFalse{w}}}{{{vp['FALSE']:.1f}\\%}}")
        L.append(f"\\newcommand{{\\cmpPctUncertain{w}}}{{{vp['UNCERTAIN']:.1f}\\%}}")
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")


def write_md(D, path):
    years = list(D)
    L = ["# Cross-year comparison: LLEO claim verification (2023-2025)", "",
         "| Metric | " + " | ".join(years) + " |",
         "|---|" + "---|" * len(years)]
    L.append("| Claims | " + " | ".join(f"{D[y]['n_claims']:,}" for y in years) + " |")
    L.append("| Analysed | " + " | ".join(f"{D[y]['analysed']:,}" for y in years) + " |")
    L.append("| Corroborated % | " + " | ".join(f"{D[y]['verdict_pct']['TRUE']:.1f}" for y in years) + " |")
    L.append("| Contradicted % | " + " | ".join(f"{D[y]['verdict_pct']['FALSE']:.1f}" for y in years) + " |")
    L.append("| Under-determined % | " + " | ".join(f"{D[y]['verdict_pct']['UNCERTAIN']:.1f}" for y in years) + " |")
    for f, lab in [("restoration", "Restoration corrob. %"), ("reforestation", "Reforestation corrob. %"),
                   ("solar_farm", "Solar corrob. %"), ("wind_farm", "Wind corrob. %")]:
        L.append(f"| {lab} | " + " | ".join(f"{D[y]['by_feature'].get(f, {}).get('pct_true', 0):.1f}" for y in years) + " |")
    y0, yN = years[0], years[-1]
    dT = D[yN]["verdict_pct"]["TRUE"] - D[y0]["verdict_pct"]["TRUE"]
    L += ["", "## Takeaways", "",
          f"- Corroboration rose from {D[y0]['verdict_pct']['TRUE']:.1f}% ({y0}) to "
          f"{D[yN]['verdict_pct']['TRUE']:.1f}% ({yN}), a {dT:+.1f} pp change.",
          "- Vegetation claims (restoration, reforestation) are corroborated far more often than "
          "solar/wind in every year.",
          "- The under-determined share stays the majority (~two-thirds) throughout.",
          f"- Sample sizes differ markedly (2023 n={D['2023']['n_claims'] if '2023' in D else '?'}, "
          f"2025 n={D['2025']['n_claims'] if '2025' in D else '?'}); small-n cells (e.g. 2025 wind) are noisy."]
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")



def load_year_rows(pairs):
    """For each YEAR=PATH, load that run's results.csv rows (for change + lat/lon)."""
    out = {}
    for tok in pairs:
        if "=" not in tok:
            continue
        y, p = tok.split("=", 1)
        cand = []
        if os.path.isdir(p):
            cand.append(os.path.join(p, "results.csv"))
        else:
            d = os.path.dirname(os.path.abspath(p))
            cand += [os.path.join(d, "results.csv"), os.path.join(os.path.dirname(d), "results.csv")]
        f = next((c for c in cand if os.path.exists(c)), None)
        if not f:
            continue
        try:
            csv.field_size_limit(10_000_000)
        except OverflowError:
            csv.field_size_limit(2**31 - 1)
        out[y] = list(csv.DictReader(open(f, encoding="utf-8")))
    return dict(sorted(out.items()))


def _years(D):
    return list(D)


def fig_corpus_multi(D, outdir, fmt, dpi):
    years = list(D)
    feats = ["restoration", "reforestation", "other", "solar_farm", "wind_farm"]
    flab = {"restoration": "Restoration", "reforestation": "Reforest.", "other": "Other",
            "solar_farm": "Solar", "wind_farm": "Wind"}
    verifs = ["high", "medium", "low"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.4))
    w = 0.8 / len(years)
    x = np.arange(len(feats))
    for j, y in enumerate(years):
        corp = D[y]["corpus"]["feature"]; tot = sum(corp.values()) or 1
        vals = [100 * corp.get(f, 0) / tot for f in feats]
        ax1.bar(x + (j - (len(years) - 1) / 2) * w, vals, w, color=YEAR_COLOR.get(y), label=y)
    ax1.set_xticks(x, [flab[f] for f in feats]); ax1.set_ylabel("Share of claims (%)")
    ax1.set_title("Observable-feature mix"); ax1.legend(title="Year", frameon=False)
    xv = np.arange(len(verifs))
    for j, y in enumerate(years):
        ver = D[y]["corpus"]["verifiability"]; tot = sum(ver.values()) or 1
        vals = [100 * ver.get(v, 0) / tot for v in verifs]
        ax2.bar(xv + (j - (len(years) - 1) / 2) * w, vals, w, color=YEAR_COLOR.get(y), label=y)
    ax2.set_xticks(xv, [v.capitalize() for v in verifs]); ax2.set_ylabel("Share of claims (%)")
    ax2.set_title("Sentinel-2 verifiability mix")
    fig.suptitle("Corpus composition by reporting year", fontsize=13, fontweight="bold")
    fig.tight_layout()
    return save(fig, "compare_corpus_composition", outdir, fmt, dpi)


def fig_coverage_multi(D, outdir, fmt, dpi):
    years = list(D); tools = ["ndvi", "animation", "water_quality", "air_quality"]
    tlab = {"ndvi": "NDVI", "animation": "Time-lapse", "water_quality": "Water", "air_quality": "Air"}
    x = np.arange(len(tools)); w = 0.8 / len(years)
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    for j, y in enumerate(years):
        plan = D[y]["tool_planned"]; ok = D[y]["tool_succeeded"]
        vals = [100 * ok.get(t, 0) / plan[t] if plan.get(t) else 0 for t in tools]
        bars = ax.bar(x + (j - (len(years) - 1) / 2) * w, vals, w, color=YEAR_COLOR.get(y), label=y)
        ax.bar_label(bars, fmt="%.0f", padding=2, fontsize=7)
    ax.set_xticks(x, [tlab[t] for t in tools]); ax.set_ylabel("Tool success rate (%)")
    ax.set_ylim(0, 109); ax.set_title("Per-tool success rate by reporting year")
    ax.legend(title="Year", frameon=False)
    return save(fig, "compare_coverage", outdir, fmt, dpi)


def fig_ndvi_hist_multi(R, outdir, fmt, dpi):
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    bins = np.linspace(-0.4, 0.4, 41)
    any_data = False
    for y, rows in R.items():
        ch = []
        for r in rows:
            v = (r.get("change") or "").strip()
            try:
                c = float(v)
            except ValueError:
                continue
            if -0.4 <= c <= 0.4:
                ch.append(c)
        if ch:
            any_data = True
            ax.hist(ch, bins=bins, histtype="step", density=True, lw=2,
                    color=YEAR_COLOR.get(y), label=f"{y} (n={len(ch)})")
    if not any_data:
        plt.close(fig); return []
    ax.axvspan(-0.02, 0.02, color="0.5", alpha=0.12, label="Inconclusive band ($\\pm$0.02)")
    ax.axvline(0, color="k", lw=0.6)
    ax.set_xlabel("Mean NDVI change (baseline $\\to$ reporting year)"); ax.set_ylabel("Density")
    ax.set_title("Land-cover change distribution by reporting year")
    ax.legend(frameon=False)
    return save(fig, "compare_ndvi_change_hist", outdir, fmt, dpi)


def fig_geo_multi(R, outdir, fmt, dpi):
    fig, ax = plt.subplots(figsize=(11, 5.6))
    any_data = False
    for y, rows in R.items():
        pts = []
        for r in rows:
            try:
                x = float(r["lon"]); yy = float(r["lat"])
            except (ValueError, KeyError, TypeError):
                continue
            pts.append((x, yy))
        if pts:
            any_data = True
            xs, ys = zip(*pts)
            ax.scatter(xs, ys, s=12, alpha=0.5, edgecolors="none", color=YEAR_COLOR.get(y),
                       label=f"{y} (n={len(pts)})")
    if not any_data:
        plt.close(fig); return []
    ax.set_xlabel("Longitude"); ax.set_ylabel("Latitude")
    ax.set_aspect("equal", adjustable="datalim"); ax.grid(True, alpha=0.3)
    ax.set_title("Geographic distribution of claims, by reporting year")
    ax.legend(frameon=False, loc="lower left")
    return save(fig, "compare_geography", outdir, fmt, dpi)


def main():
    ap = argparse.ArgumentParser(description="Cross-year comparison of LLEO claim runs.")
    ap.add_argument("pairs", nargs="*", help="YEAR=run_dir_or_stats.json (omit to use defaults)")
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "comparison"))
    ap.add_argument("--formats", default="png,pdf")
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args()

    pairs = args.pairs or [f"{y}={p}" for y, p in DEFAULTS.items()]
    D = load(pairs)
    if len(D) < 2:
        sys.exit("[compare_years] need at least two years to compare.")
    os.makedirs(args.out, exist_ok=True)
    fmt = [x.strip() for x in args.formats.split(",") if x.strip()]

    R = load_year_rows(pairs)
    made = []
    for fn in (fig_verdict_mix, fig_trend, fig_by_feature, fig_by_verif, fig_corpus_size,
               fig_corpus_multi, fig_coverage_multi):
        made += fn(D, args.out, fmt, args.dpi)
    made += fig_ndvi_hist_multi(R, args.out, fmt, args.dpi)
    made += fig_geo_multi(R, args.out, fmt, args.dpi)
    write_table_tex(D, os.path.join(args.out, "comparison_table.tex"))
    write_stats_tex(D, os.path.join(args.out, "comparison_stats.tex"))
    write_md(D, os.path.join(args.out, "comparison.md"))

    print(f"[compare_years] years: {', '.join(D)}")
    print(f"[compare_years] wrote {len(made)} figures + comparison_table.tex + comparison_stats.tex + comparison.md to {args.out}")
    for p in made:
        if p.endswith(".png"):
            print("   ", os.path.basename(p))


if __name__ == "__main__":
    main()
