#!/usr/bin/env python3
"""
make_verification_sample.py - draw a seeded random human-annotation sample.

Builds a stratified random sample (default 60%) of claims across one or more
claims_runner runs and writes a ready-to-fill annotation sheet. Each row carries the
claim, its geolocation, and LLEO's verdict, plus EMPTY columns for a human annotator
(geolocation correct? claim verdict? confidence? notes) and for the LLM second rater
(filled by llm_judge.py). No labels are invented -- the sheet is for real annotation.

Usage
-----
    python make_verification_sample.py 2023=<run> 2024=<run> 2025=<run>
    python make_verification_sample.py 2024=<run> --frac 0.6 --seed 42 --out verification_sample.csv

Stratified by (year, LLEO verdict) so the 60% mirrors the full distribution.
"""
from __future__ import annotations
import argparse, csv, os, random

HUMAN_COLS = ["human_geo_correct", "human_claim_verdict", "human_confidence", "human_notes"]
LLM_COLS = ["llm_geo_confidence", "llm_claim_verdict", "llm_confidence", "llm_rationale"]
KEEP = ["year", "idx", "company", "location", "lat", "lon", "coord_precision",
        "observable_feature", "sentinel2_verifiability", "claim",
        "lleo_question_short", "claim_true", "change"]


def load(run):
    try:
        csv.field_size_limit(10_000_000)
    except OverflowError:
        csv.field_size_limit(2**31 - 1)
    p = run if run.lower().endswith(".csv") else os.path.join(run, "results.csv")
    return list(csv.DictReader(open(p, encoding="utf-8")))


def main():
    ap = argparse.ArgumentParser(description="Build a seeded human-annotation sample sheet.")
    ap.add_argument("runs", nargs="+", help="YEAR=run_dir_or_results.csv")
    ap.add_argument("--frac", type=float, default=0.60)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="verification_sample.csv")
    args = ap.parse_args()
    rng = random.Random(args.seed)

    strata = {}
    for tok in args.runs:
        year, path = tok.split("=", 1) if "=" in tok else ("", tok)
        for r in load(path):
            r["year"] = year
            strata.setdefault((year, r.get("claim_true", "")), []).append(r)

    sample = []
    for key, rows in strata.items():
        rows = sorted(rows, key=lambda r: int(r.get("idx", 0)))
        k = round(len(rows) * args.frac)
        sample += rng.sample(rows, k) if k <= len(rows) else rows
    sample.sort(key=lambda r: (r["year"], int(r.get("idx", 0))))

    cols = KEEP + HUMAN_COLS + LLM_COLS
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in sample:
            row = {c: r.get(c, "") for c in KEEP}
            for c in HUMAN_COLS + LLM_COLS:
                row[c] = ""
            w.writerow(row)

    total = sum(len(v) for v in strata.values())
    print(f"[sample] {len(sample)} / {total} claims ({100*len(sample)/total:.0f}%) -> {args.out}")
    by_year = {}
    for r in sample:
        by_year[r["year"]] = by_year.get(r["year"], 0) + 1
    print("[sample] per year:", by_year)
    print("[sample] annotators fill:", ", ".join(HUMAN_COLS))
    print("[sample] llm_judge.py fills:", ", ".join(LLM_COLS))


if __name__ == "__main__":
    main()
