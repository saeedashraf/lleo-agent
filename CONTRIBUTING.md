# Contributing to LLEO Agent

Thanks for your interest. LLEO Agent is the open-source core of
[LLEO](https://lleo.earth): an agentic Earth-observation toolkit where an LLM
coordinates six satellite / geospatial tools exposed over a local
[MCP](https://modelcontextprotocol.io) server. Contributions of all sizes are
welcome — new tools, skills, bug fixes, docs, and extensions of the research
pipeline.

## Ground rules

- **Never commit secrets.** `.env`, service-account JSON files and API keys are
  git-ignored on purpose. If you accidentally push a credential, rotate it
  immediately and open an issue so we can scrub history.
- **Earth Engine costs quota.** Keep test runs small (one place, one year) and
  prefer `python test_endpoints.py --only weather,business` while iterating on
  anything that is not an EE tool.
- Be kind and constructive in issues and reviews.

## Getting set up

```bash
git clone https://github.com/saeedashraf/lleo-agent.git
cd lleo-agent
python -m venv venv && venv\Scripts\activate      # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                              # fill in keys + credential path
cp .mcp.example.json .mcp.json                    # adjust python / server paths
python cli.py weather "Lisbon"                    # quick sanity check (no EE quota)
python test_endpoints.py --skip animation         # full end-to-end check
```

You need a Google Cloud service-account JSON with **Earth Engine**, **Places API
(New)** and **Geocoding API** enabled, plus an **OpenWeather** key. See the
README for the full authentication matrix.

## Ways to contribute

### 1. Add a new tool

1. Create `tools/<name>.py` with a `run(...)` function that returns the standard
   result dict:
   ```python
   {"status": "completed" | "failed", "tool": "lleo_<name>",
    "summary": "<one readable paragraph>", "files": {...}, "data": {...}}
   ```
   Reuse `core.geocoding.geocode`, `core.earth_engine.ensure_ee`,
   `core.visualization` (maps / legends / dashboards) and `core.outputs`
   (timestamped output folder) so artifacts look and behave like the others.
2. Register it in `mcp_server/server.py` with a single `@mcp.tool()` wrapper
   that calls `_safe(<module>.run, ...)`. Write a precise docstring — the agent
   reads it to decide when to call the tool.
3. Add a sub-command in `cli.py` and a test case in `test_endpoints.py`
   (`TESTS` dict) that asserts the artifacts exist and the data is sane.
4. Document it in the README tools table and the "Outputs & visualization" list.

### 2. Share a skill

Turn a repeatable analysis (dNBR burn severity, NDBI built-up index, DEM slope,
an NDVI × population overlay …) into a playbook under
`.claude/skills/<name>/SKILL.md`, optionally with a script next to it. Describe
when to use it, the parameters to resolve first, and the expected artifacts.

### 3. Extend the research pipeline

The claim-verification study lives in `lleo_paper_codes/` (see
[`README_paper.md`](README_paper.md)). Useful contributions:

- running `claims_runner.py` on a new claim vintage (e.g. 2026) and documenting
  the window you chose;
- new verdict rules or indicators (water / air evidence feeding the verdict);
- additional second-rater studies (human or LLM) via
  `make_verification_sample.py` / `llm_judge.py`;
- figure or statistics improvements in `plot_maker.py` / `compare_years.py`.

Note that `lleo_paper_codes/tools` and `lleo_paper_codes/core` are intended to
stay **byte-identical** to the top-level `tools/` and `core/`. If you change the
base tools, re-copy them and mention it in the PR.

### 4. Report bugs and request features

Open a [GitHub issue](https://github.com/saeedashraf/lleo-agent/issues) with:
the tool / script involved, the exact command, the location and date range,
the error output, and whether the preflight in `test_endpoints.py` passed.

## Pull-request checklist

- [ ] Branch from `main`; one focused change per PR.
- [ ] `python test_endpoints.py` passes (or `--only` / `--skip` with a note on
      what you could not run and why).
- [ ] No `.env`, `*.json` credentials, `outputs/` artifacts or `__pycache__`
      in the diff.
- [ ] README / README_paper updated if behaviour, inputs or outputs changed.
- [ ] Commit messages explain *why*, not just *what*.

## Code style

Plain Python 3.11+, type hints where they help, no heavy frameworks. Keep
tools self-contained (`run()` in, result dict out), keep Earth Engine calls
server-side and batched, and keep the agent-facing docstrings short and
decision-oriented.

## License

By contributing you agree that your contributions are licensed under the
[Apache License 2.0](LICENSE) that covers this project.
