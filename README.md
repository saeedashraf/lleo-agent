# LLEO agent (Option A)

An internal, agentic Earth-observation tool. **Claude is the brain**; the six LLEO
capabilities live behind one local **MCP server**. No UI, no auth, no billing.

Ask in natural language ("land-use change in the Amazon 2020→today", "is Lake Geneva
getting murkier?", "timelapse of Dubai airport 2024"), and Claude resolves the
parameters, calls the right tool, checks the result, and answers — streaming its
plan and decisions as it goes.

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

All analysis logic is lifted faithfully from the LLEO backend processors.

## Setup

1. Put the service-account JSON **one level up**, beside this repo
   (`../gen-lang-client-0709485529-7db838c888b4.json`), shared across projects.
2. `cp .env.example .env` and add `GOOGLE_MAPS_API_KEY` / `GOOGLE_PLACES_API_KEY`
   / `OPENWEATHER_API_KEY` (the JSON does NOT cover these).
3. `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`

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

## Layout

```
CLAUDE.md            constitution / standing rules
.mcp.json            points Claude at the MCP server (stdio)
.claude/agents/      subagents (earth-observation, local-context)
.claude/skills/      playbooks (land-use-change, timelapse, site-brief)
mcp_server/server.py exposes the 6 tools over stdio
tools/               the six capabilities (faithful to LLEO processors)
core/                config, earth_engine init, geocoding, visualization, outputs
cli.py               run a tool from the terminal
outputs/             generated maps/charts/gifs (gitignored)
```
