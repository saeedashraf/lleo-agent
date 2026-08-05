#!/usr/bin/env python3
"""
llm_judge.py - LLM-as-judge second rater for geolocation + claim plausibility.

For each row of a results/sample CSV, asks an LLM to rate (1) whether the resolved
lat/long plausibly matches the place named in the claim (0-1 confidence) and (2) whether
the claim is plausibly true / verifiable (agree | disagree | uncertain, with a 0-1
confidence), returning strict JSON. Supports OpenAI and Anthropic; the API key is read
from the environment (OPENAI_API_KEY or ANTHROPIC_API_KEY). This is a documented,
transparent automated second rater -- it is NOT a human label.

Usage
-----
    python llm_judge.py verification_sample.csv --dry-run          # print one prompt, no API call
    OPENAI_API_KEY=...  python llm_judge.py verification_sample.csv --provider openai  --model gpt-4o
    ANTHROPIC_API_KEY=... python llm_judge.py verification_sample.csv --provider anthropic --model claude-opus-4-8
    python llm_judge.py verification_sample.csv --limit 50 --out llm_judgements.csv
"""
from __future__ import annotations
import argparse, csv, json, os, sys, time

PROMPT = """You are auditing a corporate environmental claim and the coordinates a system resolved for it.

Claim: "{claim}"
Place named / implied: {location}
Resolved coordinates: latitude={lat}, longitude={lon}

Return ONLY a JSON object with exactly these keys:
{{"geo_match_confidence": <number 0-1>,
  "geo_comment": "<one sentence>",
  "claim_assessment": "agree" | "disagree" | "uncertain",
  "claim_confidence": <number 0-1>,
  "claim_comment": "<one sentence>"}}

geo_match_confidence: probability that the coordinates fall at/near the place named in the claim.
claim_assessment: on general knowledge, is the claim plausibly true and verifiable? claim_confidence: your certainty."""

OUT_COLS = ["llm_geo_confidence", "llm_claim_verdict", "llm_confidence", "llm_rationale"]


def call_openai(model, prompt, key):
    from openai import OpenAI
    c = OpenAI(api_key=key)
    r = c.chat.completions.create(model=model, temperature=0,
                                  messages=[{"role": "user", "content": prompt}],
                                  response_format={"type": "json_object"})
    return r.choices[0].message.content


def call_anthropic(model, prompt, key):
    import anthropic
    c = anthropic.Anthropic(api_key=key)
    r = c.messages.create(model=model, max_tokens=400, temperature=0,
                          messages=[{"role": "user", "content": prompt}])
    return r.content[0].text


def main():
    ap = argparse.ArgumentParser(description="LLM-as-judge geolocation + claim second rater.")
    ap.add_argument("csv", help="results.csv or verification_sample.csv")
    ap.add_argument("--provider", choices=["openai", "anthropic"], default="openai")
    ap.add_argument("--model", default="gpt-4o")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default="llm_judgements.csv")
    ap.add_argument("--dry-run", action="store_true", help="print one prompt and exit (no API call)")
    args = ap.parse_args()

    try:
        csv.field_size_limit(10_000_000)
    except OverflowError:
        csv.field_size_limit(2**31 - 1)
    rows = list(csv.DictReader(open(args.csv, encoding="utf-8")))
    if args.limit:
        rows = rows[: args.limit]

    if args.dry_run:
        r = rows[0]
        print("=== example prompt (row idx %s) ===\n" % r.get("idx"))
        print(PROMPT.format(claim=r.get("claim", ""), location=r.get("location", ""),
                            lat=r.get("lat", ""), lon=r.get("lon", "")))
        print("\n[dry-run] no API called. Set %s and drop --dry-run to run."
              % ("OPENAI_API_KEY" if args.provider == "openai" else "ANTHROPIC_API_KEY"))
        return

    key = os.getenv("OPENAI_API_KEY" if args.provider == "openai" else "ANTHROPIC_API_KEY")
    if not key:
        sys.exit("Set OPENAI_API_KEY or ANTHROPIC_API_KEY in the environment.")
    call = call_openai if args.provider == "openai" else call_anthropic

    fieldnames = list(rows[0].keys()) + [c for c in OUT_COLS if c not in rows[0]]
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for i, r in enumerate(rows, 1):
            try:
                raw = call(args.model, PROMPT.format(claim=r.get("claim", ""),
                           location=r.get("location", ""), lat=r.get("lat", ""), lon=r.get("lon", "")), key)
                j = json.loads(raw)
                r["llm_geo_confidence"] = j.get("geo_match_confidence", "")
                r["llm_claim_verdict"] = j.get("claim_assessment", "")
                r["llm_confidence"] = j.get("claim_confidence", "")
                r["llm_rationale"] = (j.get("geo_comment", "") + " | " + j.get("claim_comment", "")).strip(" |")
            except Exception as e:
                r["llm_rationale"] = f"ERROR: {type(e).__name__}: {e}"
            w.writerow(r)
            if i % 25 == 0:
                f.flush(); print(f"  judged {i}/{len(rows)}")
            time.sleep(0.2)
    print(f"[llm_judge] wrote {args.out} ({len(rows)} rows, provider={args.provider}, model={args.model})")


if __name__ == "__main__":
    main()
