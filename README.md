# LLEO agent

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](requirements.txt)
[![MCP](https://img.shields.io/badge/MCP-stdio%20server-black.svg)](mcp_server/server.py)

The open-source core of [LLEO](https://lleo.earth): an agentic Earth-observation
toolkit. **An LLM is the coordinator**; the six LLEO capabilities live behind one
local **MCP server**. No UI, no auth, no billing — just the agent and the tools.

Ask in natural language ("land-use change in the Amazon 2020→today", "is Lake Geneva
getting murkier?", "timelapse of Dubai airport 2024"), and the agent resolves the
parameters, calls the right tool, checks the result, and answers — streaming its
plan and decisions as it goes. Built for [Claude Code](https://docs.anthropic.com/claude-code),
but the MCP server works with any MCP client.

Want to help? See **[CONTRIBUTING.md](CONTRIBUTING.md)** — new tools, skills, bug
reports and extensions of the research pipeline are all welcome.

## Architecture (matches the deck)

```
You ─► Claude (coordinator)
        ├─ resolve parameters (location, dates, resolution, indicators …)
        ├─ subagents:  earth-observation   |   local-context
        ├─ skills:     land-use-change · timelapse · site-brief  (+ on the fly)
        ▼  local stdio (no auth)
     LLEO MCP server  →  6 tools
        ▼
     Earth Engine · OpenWeather · Google Places
        ▼
     verdict ─► answer   (or ↻ iterate)        artifacts → outputs/
```

## Tools (the six endpoints)

| Tool | Source | What it does |
|------|--------|--------------|
| `lleo_ndvi` | Earth Engine (Sentinel-2) | vegetation / land-use change |
| `lleo_air_quality` | Earth Engine (Sentinel-5P) | NO2 / SO2 / CO / O3 / CH4 |
| `lleo_water_quality` | Earth Engine (Sentinel-2) | NDWI, turbidity, chlorophyll, TSM, CDOM |
| `lleo_animation` | Earth Engine (Sentinel-2) | monthly-median timelapse GIF |
| `lleo_weather` | OpenWeather | current + 5-day forecast |
| `lleo_business` | Google Places | nearby businesses / POIs |

All analysis logic — and the per-index thematic maps + multi-panel dashboards — is
lifted faithfully from the LLEO backend processors and visualization modules.

## Setup

1. **Service-account JSON** (Earth Engine + Places OAuth). Either point
   `GOOGLE_APPLICATION_CREDENTIALS` at it, or save it as `service-account.json`
   in the repo root or one level up (both are git-ignored; the project id is
   read from the file). On the GCP project, enable **Earth Engine**, **Places
   API (New)**, and **Geocoding API**, with billing attached.
2. `cp .env.example .env` and fill it in:
   - `GOOGLE_APPLICATION_CREDENTIALS` — path to the JSON (relative to the repo root).
   - `GOOGLE_CLOUD_PROJECT` — optional; defaults to the `project_id` in the JSON.
   - `OPENWEATHER_API_KEY` — **required** for the weather tool (OpenWeather is a
     third party, not covered by the Google JSON).
   - `GOOGLE_MAPS_API_KEY` — recommended: the Geocoding API needs a *plain key*
     (OAuth/JSON is refused), so without it geocoding falls back to free Open-Meteo
     (name-only — misses landmarks like "Central Park, New York").
   - `GOOGLE_PLACES_API_KEY` — optional: if blank, the business tool authenticates
     Places API (New) through the service-account JSON via OAuth (`core/gcp_auth.py`).
3. `python -m venv venv && venv\Scripts\activate && pip install -r requirements.txt`
   (macOS/Linux: `python3 -m venv .venv && source .venv/bin/activate && …`).
4. `cp .mcp.example.json .mcp.json` and set the `command` to your venv's Python
   (absolute path on Windows) — `.mcp.json` is git-ignored because it is
   machine-specific.

### Authentication at a glance

| Capability | Auth used | If the key/JSON is missing |
|------------|-----------|----------------------------|
| Earth Engine (ndvi / air / water / animation) | service-account JSON | tool errors |
| Geocoding (place name → lat/lon) | `GOOGLE_MAPS_API_KEY` (plain key — OAuth refused) | falls back to Open-Meteo (name-only) |
| Places / business | `GOOGLE_PLACES_API_KEY`, else JSON via OAuth | failed result |
| Weather | `OPENWEATHER_API_KEY` | failed result |

## Outputs & visualization

Each tool writes artifacts to `outputs/<timestamp>_<kind>/` and returns the paths.
Maps are folium HTML (OpenStreetMap + Esri-satellite base, per-layer **colour-scale
legends**, a dashed analysis boundary, a centre marker); charts are multi-panel
matplotlib PNGs with a low-DPI `*_preview.png` alongside.

- `lleo_ndvi` — 4-class vegetation classification (bare/water · sparse · moderate ·
  dense) with per-class area %; NDVI + ΔNDVI layers; distribution pies + change bars.
- `lleo_water_quality` — 5 index layers + a **WQI composite (0–100)** with weighted
  sub-scores and quality class.
- `lleo_air_quality` — every pollutant as its own layer/range + a colour-scale strip
  (the original's synthetic AQI/temporal panels are intentionally omitted).
- `lleo_animation` — frames annotated with date, frame counter and lat/lon ticks;
  empty months become black placeholders; a `summary.json` records per-frame scenes.
- `lleo_weather` — 6-panel forecast dashboard + a map with the 5 OpenWeatherMap tile
  overlays; data enriched with pressure, wind dir/gust, clouds, precip, visibility,
  sunrise/sunset.
- `lleo_business` — rating-coloured markers with type icons, a search-radius circle
  and rich popups (rating, price, phone, website, types); 4-panel dashboard.

## Testing

`test_endpoints.py` exercises all six tools against the real services on each run:

```bash
python test_endpoints.py                  # all six, fresh random config
python test_endpoints.py --seed 7         # reproducible config
python test_endpoints.py --runs 3         # 3 randomized rounds
python test_endpoints.py --only weather,business
python test_endpoints.py --skip animation # animation is the slow one
```

It (1) runs a **preflight** that fails if any key/credential is missing — the very
conditions that would cause a silent fallback; (2) picks **randomised** locations /
years / pollutants from curated pools that reliably have data; (3) asserts geocoding
resolved via **Google**, never the Open-Meteo fallback; and (4) checks every expected
artifact exists and is non-trivial, with per-tool data sanity checks. Exit code is
non-zero on any failure. Note: the EE tools consume Earth Engine quota on every run.

## Run

With Claude Code (the agent), from the repo root:
```bash
claude
```
`.mcp.json` auto-launches the MCP server; `/agents` shows the subagents, `/skills`
the playbooks. Then just ask.

Or test a tool directly, no agent:
```bash
python cli.py weather "Lisbon"
python cli.py ndvi "Central Park, New York" 2023 2024
python cli.py animation "Dubai airport" 2024 2025 --start-month 3 --end-month 6
```

## Build on the fly

If a request needs something the six tools don't cover (dNBR, NDBI, a custom
overlay), Claude writes and runs the Earth Engine code itself using `core/`
helpers, then can save it as a new skill under `.claude/skills/`.

## Research / paper pipeline

A study built on these tools — verifying corporate environmental claims against
Sentinel-2 — lives alongside the agent:

- [`lleo_paper_codes/`](lleo_paper_codes/) — the pipeline: `claims_runner.py`
  (routes each claim to the LLEO tools + a rule-based NDVI verdict), `plot_maker.py`
  (per-vintage figures + LaTeX stats), `compare_years.py` / `sector_trends.py`
  (cross-vintage analysis), and `make_verification_sample.py` + `llm_judge.py`
  (human + LLM second raters). Its `tools/` and `core/` are byte-identical copies of
  this repo.
- [`lleo_paper_data/`](lleo_paper_data/) — the analysed dataset: three claim
  **vintages** (`2023/`, `2024/`, `2025/`), each a `claims_runner` run (per-claim
  artifacts + `results.csv`/`results.jsonl`), all verified against a fixed
  2022→2025 window.

See **[README_paper.md](README_paper.md)** for the full pipeline, data schema,
per-vintage coverage/verdict tables, and how to continue for 2026.

## Layout

```
LICENSE              Apache-2.0
CONTRIBUTING.md      how to add tools / skills / extend the paper pipeline
CLAUDE.md            constitution / standing rules
.mcp.example.json    template for .mcp.json (git-ignored, machine-specific)
.claude/agents/      subagents (earth-observation, local-context)
.claude/skills/      playbooks (land-use-change, timelapse, site-brief)
mcp_server/server.py exposes the 6 tools over stdio
tools/               the six capabilities (faithful to LLEO processors + viz)
core/                config, earth_engine init, gcp_auth (OAuth token), geocoding,
                     visualization (maps/legends/dashboards), outputs
cli.py               run a tool from the terminal
test_endpoints.py    end-to-end smoke test for all six endpoints
outputs/             generated maps/charts/gifs/previews (gitignored)
lleo_paper_codes/    research pipeline built on the tools (see README_paper.md)
lleo_paper_data/     analysed claim-verification dataset (2023/2024/2025) — not in
                     git (large generated artifacts); available on request
```

## License

Apache License 2.0 — see [LICENSE](LICENSE). Satellite data via Google Earth Engine (Copernicus
Sentinel-2 / Sentinel-5P) is subject to the respective data providers' terms.
