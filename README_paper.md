# LLEO paper — satellite claim-verification pipeline

Research codebase for the paper built on the **LLEO** Earth-observation agent. It
takes a corpus of **corporate environmental / sustainability claims** (e.g. "we
reforested site X", "we built a solar farm at Y"), routes each to the LLEO tools,
derives a rule-based **TRUE / FALSE / UNCERTAIN** verdict from Sentinel-2 NDVI
change, and produces the figures, tables and LaTeX macros used in the paper. A
separate **LLM-as-judge** and a **human verification sample** provide independent
second raters.

Code lives in [`lleo_paper_codes/`](lleo_paper_codes/); the analysed dataset lives
in [`lleo_paper_data/`](lleo_paper_data/) (`2023/`, `2024/`, `2025/`).

## Relationship to the base repo

- [`lleo_paper_codes/tools/`](lleo_paper_codes/tools/) and
  [`lleo_paper_codes/core/`](lleo_paper_codes/core/) are **byte-identical** copies
  of the main LLEO repo (verified by `diff`). The pipeline calls the tools as plain
  Python imports (`tools.ndvi.run(...)`), **not** over MCP.
- `cli.py`, `CLAUDE.md`, `README.md`, `.env.example`, `requirements.txt` inside
  `lleo_paper_codes/` are also copies of the base repo, bundled so the paper code is
  self-contained/reproducible. They are **not** paper-specific.
- The genuinely new work is the **six pipeline scripts** below.

## Pipeline (data flow)

```
  (external) claims_<year>.csv          # company · claim · location · lat/long ·
        │                               # coord_precision · observable_feature ·
        │                               # sentinel2_verifiability · lleo_question_*
        ▼
  claims_runner.py                      # routes each claim to LLEO tools, runs them,
        │                               # rule-based NDVI verdict, copies artifacts
        ├────────────► lleo_paper_data/<year>/claims/NNNN_<company-location>/
        │                                   ndvi_*, water_quality_*, air_*,
        │                                   animation_*, answer.md
        └────────────► lleo_paper_data/<year>/results.csv  +  results.jsonl
                              │
             ┌────────────────┼─────────────────────────────┐
             ▼                ▼                             ▼
      plot_maker.py     make_verification_sample.py   sector_trends.py
      (per year)        (stratified 60% sample)       (sector/company Δ,
             │                │                        reads results.csv直)
             ▼                ▼
   <year>/images/ +     verification_sample.csv ──► humans fill human_*
   stats_<year>.json         │                 └──► llm_judge.py fills llm_*
   stats_<year>.tex          ▼
             │        (human vs LLM vs LLEO agreement analysis)
             ▼
      compare_years.py  (reads each year's stats_<year>.json + results.csv)
             ▼
   outputs/comparison/  cross-year figures + comparison_table.tex + comparison.md
```

**Inferred run order:** `claims_runner.py` (once per vintage) → `plot_maker.py <run> --year <Y>`
(once per vintage) → `compare_years.py` + `sector_trends.py` (once, across vintages);
`make_verification_sample.py` + `llm_judge.py` for the verification study.

## Scripts

| Script | Role | Reads | Writes |
|--------|------|-------|--------|
| `claims_runner.py` | Batch verification engine | `claims_<year>.csv` | `claims/NNNN_*/`, `results.csv`, `results.jsonl` |
| `plot_maker.py` | Per-vintage figures + stats | one run's `results.csv`/`.jsonl` | `<run>/images/*.png/.pdf`, `stats_<Y>.json`, `stats_<Y>.tex` |
| `compare_years.py` | Cross-vintage comparison | each `stats_<Y>.json` + `results.csv` | `outputs/comparison/compare_*.png/.pdf`, `comparison_table.tex`, `comparison.md` |
| `sector_trends.py` | Sector / company Δ 2023→2025 | each `results.csv` | `outputs/comparison/sector_trends.*`, `sector_table.tex`, `sector_stats.tex` |
| `make_verification_sample.py` | Seeded stratified annotation sheet | each `results.csv` | `verification_sample.csv` (empty human_*/llm_* cols) |
| `llm_judge.py` | LLM-as-judge 2nd rater | a `results.csv` / sample | `llm_judgements.csv` (fills `llm_*`) |
| `cli.py` | Base-repo tool runner (not paper-specific) | — | prints tool JSON |

### claims_runner.py (the engine)
- **Invoke:** `python claims_runner.py [claims_<year>.csv] [flags]`. Defaults
  `--start-year 2022 --end-year 2025`. Filters: `--feature`, `--verifiability`,
  `--company`, `--min-precision`, `--skip-no-coords`, `--limit N`/`--N`. Tool toggles:
  `--no-animation`, `--no-water`, `--no-air`, `--with-context`. `--resume DIR` to
  continue an interrupted run (results are appended live, so runs are resumable).
- **Tool routing:** NDVI **always** (it is the verdict driver); `water_quality` if
  the claim/question matches a water keyword regex; `air_quality` if it matches an
  air/emissions regex; `animation` always (unless `--no-animation`); `weather` +
  `business` only with `--with-context` (context only — never affect the verdict).
- **Verdict (`interpret_ndvi`):** features split into vegetation-expected
  (`reforestation`, `restoration`) vs built/conversion-expected (`solar_farm`,
  `wind_farm`, `other`). With `change = mean_end − mean_start` and a **±0.02** band:
  greening/browning support or contradict vegetation claims; browning (or a >2 pp
  drop in the dense-vegetation class) supports built-conversion claims. Mapped to
  `claim_true ∈ {TRUE, FALSE, UNCERTAIN}`. Fully rule-based — **no LLM** in the runner.

### llm_judge.py (independent 2nd rater)
- **Invoke:** `python llm_judge.py <csv> [--provider openai|anthropic] [--model M]`.
  Needs `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. `--dry-run` prints the prompt only.
- Asks the LLM, from **general knowledge only** (it never sees the NDVI evidence),
  for (a) geo-match confidence that lat/lon fits the named place and (b) claim
  plausibility. Fills `llm_geo_confidence, llm_claim_verdict, llm_confidence,
  llm_rationale` — the same column names `make_verification_sample.py` leaves blank.

### make_verification_sample.py (human sheet)
- **Invoke:** `python make_verification_sample.py 2023=<run> 2024=<run> 2025=<run>
  [--frac 0.60] [--seed 42]`. Seeded stratified sample by `(year, claim_true)`;
  writes `verification_sample.csv` with empty `human_*` and `llm_*` columns.

## Input schema — `claims_<year>.csv` (NOT in the repo)

The claim corpora are **produced upstream, outside these scripts** (a
claim-extraction + geocoding step not included here — no `claims_*.csv` and no
generator is checked into the repo). `claims_runner.py` expects these columns:

`company, claim, location, lat, long, coord_precision, observable_feature,
sentinel2_verifiability, lleo_question_short, lleo_question_long`

- `coord_precision` ∈ {`no location`, `not found`, `approx (region/centroid)`, `good`}
- `observable_feature` ∈ {`reforestation`, `restoration`, `solar_farm`, `wind_farm`, `other`}
- `sentinel2_verifiability` — verifiability tier used in the by-verifiability figures.

## Output schema — `results.csv` / `results.jsonl`

`idx, company, observable_feature, sentinel2_verifiability, location, lat, lon,
coord_precision, tools_run, tools_ok, start_year, end_year, status, claim_true,
trend, change, mean_start, mean_end, ndvi_summary, water_summary, air_summary,
animation_summary, short_answer, long_answer, claim_dir, error, claim,
lleo_question_short, lleo_question_long` (+ nested `analyses` in the JSONL only).

## The dataset (`lleo_paper_data/`)

Each `2023/ 2024/ 2025/` is a renamed `claims_runner` run directory (per the
`claim_dir` paths in the JSONL: `claims_run_20260626…` for 2023, `…20260620…` for
2024, `…20260630…` for 2025; the runs were executed **June 2026**). Only `2025/` has
an `images/` folder — `plot_maker.py` was run (or kept) for that vintage only.

**Important:** the three folders are different **claim vintages (corpora)**, *not*
different analysis windows — **every claim in every year is verified against the same
fixed 2022 → 2025 Sentinel-2 window** (confirmed: all rows have `start_year=2022,
end_year=2025`; animations span 48 monthly frames Jan 2022–Dec 2025). The "year" is
the claim/disclosure vintage. Only the upstream `lleo_question_*` prose varies its
*suggested* window around the reporting year — the actual tool run is always 2022→2025.

### Measured coverage & verdicts

| Vintage | Rows | Dirs | Companies | NDVI | Water | Air | Anim | Analysed¹ | TRUE | FALSE | UNCERTAIN | % Corrob.² |
|--------:|----:|----:|--------:|----:|-----:|----:|----:|--------:|-----:|------:|----------:|--------:|
| 2023 | 658 | 651 | 103 | 628 | 145 | 35 | 519 | 628 | 158 | 49 | 421 | 25.2% |
| 2024 | 1245 | 1237 | 214 | 1167 | 320 | 48 | 395 | 1167 | 305 | 88 | 774 | 26.1% |
| 2025 | 445 | 443 | 94 | 425 | 134 | 20 | **0** | 425 | 141 | 29 | 255 | 33.2% |

¹ Analysed = rows with a verdict (≈ NDVI successes, since NDVI drives the verdict).
² % Corroborated = TRUE / analysed. **2025 was run with `--no-animation`** (0
animation artifacts); **2024's animation was also partially skipped** (395/1167).
Corroboration **rises across vintages** (25% → 26% → 33%), while UNCERTAIN stays the
majority (~two-thirds) — the paper's headline. `status` splits: 2023 = 634 completed /
16 error / 8 skipped_no_location; 2024 = 1176 / 61 / 8; 2025 = 425 / 18 / 2 (errored /
skipped rows have a result row but no artifact dir). NDVI always runs; water/air are
added by claim domain; corpora skew global large-caps in 2023/24 and UK-listed firms
in 2025.

### Per-claim artifacts

- `answer.md` — Markdown report written by `claims_runner.py`: a header block
  (company, location + coords + precision, feature, verifiability, `tools_run`,
  window, status, **Verdict**), the claim text, the pre-generated short/long LLEO
  questions, then a `## Tool results` section per tool (verdict + one-line summary +
  detail paragraph + relative links to the artifacts). 2025 lacks the animation section.
- `animation_summary.json` — timelapse metadata: `location`, `frames` (48), `fps`,
  `area_km2` (2500), `dimension` (1024), `bbox`, `scenes_total`, and `per_frame[]`
  (`frame`, `label` "Jan 2022"…"Dec 2025", `scenes`, `had_data`).
- `2025/images/` — 20 files from `plot_maker.py --year 2025`: png+pdf pairs of
  `verdict_overall`, `verdict_by_feature`, `verdict_by_verifiability`,
  `corroboration_by_feature`, `tool_coverage`, `coverage_failures`, `ndvi_change_hist`,
  `corpus_composition`, `claims_geography` (each suffixed `_2025`), plus
  `stats_2025.json` and `stats_2025.tex`.

> **Reproducibility caveat:** the JSONL `analyses[].files` hold **absolute paths from
> the machine that produced the run** (`P:\lleo-agent-main\…`). Use the per-claim
> `claims/NNNN_*/` copies (relative) rather than those paths.

## Reproduce / continue for 2026

Everything downstream is deterministic given a claims CSV. To add **2026**:

1. **Get the 2026 claim corpus** `claims_2026.csv` (the upstream claim-extraction +
   geocoding step — *not* in this repo — with the input columns listed above).
2. **Run the engine** into a new vintage folder. The window is **required** for 2026
   (2023–2025 all relied on the `--start-year 2022 --end-year 2025` defaults):
   ```bash
   cd lleo_paper_codes
   # Option A — forward-shifted window (recommended): keeps "end_year = latest
   # near-complete imagery year", matching the prior protocol's spirit.
   python claims_runner.py claims_2026.csv --out ../lleo_paper_data/2026 \
       --start-year 2023 --end-year 2026 --no-animation   # match the 2025 protocol

   # Option B — fixed window: identical 2022→2025 imagery as prior vintages, so
   #   cross-vintage numbers isolate the corpus change (but "2026" then reuses old imagery).
   # python claims_runner.py claims_2026.csv --out ../lleo_paper_data/2026 \
   #     --start-year 2022 --end-year 2025 --no-animation
   ```
   Pick deliberately and document it: **Option A** gives fresh 2026 imagery (note the
   window shift when comparing); **Option B** holds imagery constant for clean
   corpus-only comparison. Add/drop `--no-animation` to match the 2025 vs 2023/24 protocol.
3. **Per-vintage figures + stats:**
   ```bash
   python plot_maker.py ../lleo_paper_data/2026 --year 2026
   # -> ../lleo_paper_data/2026/images/*.png/.pdf, stats_2026.json, stats_2026.tex
   ```
4. **Refresh cross-year outputs:** add 2026 to `compare_years.py`
   (`python compare_years.py 2023=../lleo_paper_data/2023 ... 2026=../lleo_paper_data/2026`)
   and add the 2026 run to the hardcoded `RUNS` dict in `sector_trends.py` (it has no
   CLI), then rerun both.
5. **(Optional) verification study:** `make_verification_sample.py 2026=../lleo_paper_data/2026 ...`
   then `llm_judge.py verification_sample.csv --provider anthropic --model claude-opus-4-8`.

## Environment

Same as the base repo: service-account JSON for Earth Engine
(`GOOGLE_APPLICATION_CREDENTIALS` in `lleo_paper_codes/.env`), optional
`GOOGLE_MAPS_API_KEY` (geocoding) / `GOOGLE_PLACES_API_KEY`, `OPENWEATHER_API_KEY`.
**Extra for the paper:** `llm_judge.py` additionally needs `OPENAI_API_KEY` **or**
`ANTHROPIC_API_KEY` (not listed in `.env.example`). The analysis scripts use only
stdlib + `matplotlib`/`numpy`; no `pandas`.
