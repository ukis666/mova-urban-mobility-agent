# Phase Log

Append-only, newest last.

## 2026-12-09 — Phase 0 (Claude Code)
- Inspected project root: only `MOVA_PROJECT_BRIEF.md` existed; no Git repository.
- Verified Python 3.11.9, Git 2.55.0, gh 2.97.0 (authenticated), Ollama 0.40.13, `qwen3:4b`.
- Hardware: Ryzen 7 5800H, 15.4 GB RAM, RX 6600M 8 GiB (Ollama Vulkan, 100% GPU offload).
- Diagnosed the earlier Ollama connection warning (server not running at that time; D-005).
- Probed thinking behaviour: `think:false` leaks reasoning into content for this thinking-only
  model; selected `hidden` mode (D-004).
- `git init -b main`; `origin` set to the user's repository.
- Created `.venv` and installed pinned dependencies (MCP SDK 2.3.0, FastAPI, httpx, pytest).
- Created agent instructions, architecture, decisions, test plan and state files.
- Result: **PASS** (no destructive Git/filesystem actions).

## 2026-12-09 — Phase 1 (Claude Code)
- Implemented the vertical slice: sample city + deterministic multimodal router (`mova/domain/`),
  MCP server with 5 tools and 2 resources (`mova/mcp_server/`), stdio MCP client with runtime
  discovery (`mova/mcp_client/`), Ollama adapter with thinking suppression (`mova/llm/`), bounded
  agent loop with trace (`mova/agent/`), FastAPI dashboard (`mova/web/`), `run_mova.bat`,
  acceptance runner (`scripts/phase1_acceptance.py`).
- MCP SDK 2.3.0 API differences handled (FastMCP → `MCPServer`). pytest async-generator fixtures
  broke anyio cancel scopes; tests now open the MCP client inside each test.
- `pytest -q`: 37 passed.
- Real qwen3:4b acceptance: run 1 — 7/7 PASS but report not saved (false-positive guard, D-010);
  run 2 — 7/7 PASS, saved as `docs/test_results/phase1/acceptance_20261209_144214.{json,md}`.
  P1-S6 took different valid paths across runs (tool-side rejection vs model-side rejection).
- Dashboard verified in the browser with a real query (3 MCP calls, route table, map highlight,
  trace). Layout fixed for short viewports. `run_mova.bat` verified (env check → server → health OK).
- User instruction mid-phase: disabled automatic commit/PR attribution (`.claude/settings.json`),
  added the commit convention to AGENTS.md §7 (D-011). Phase 0 commit trailer left as is
  (published history; correction procedure in RESUME.md).
- Result: **PASS**. Stopped before Phase 2, awaiting user approval.

## 2026-12-09 — LLM performance optimisation (user-directed, before Phase 2) — PASS
- Pulled `qwen3:4b-instruct` (Instruct-2507); kept `qwen3:4b`. Measured backends: Ollama Vulkan
  (in use), ROCm unsupported (CPU fallback), llama.cpp direct with/without flash attention.
- Root cause of slowness: hidden reasoning tokens (thinking model) and super-linear prompt
  processing with flash attention on this GPU. Fixes: instruct model, compact model observations,
  ctx 8192, temp 0.2, keep-alive + warm-up, argument-grounding guard (D-012, D-013).
- Acceptance 7/7 in 45.4 s (was 346.5 s); multi-tool ~15 s; simple 2–4 s. Commit `0063911`.

## 2026-12-09 — Phase 2: city graph and interactive map — PASS
- City generator `scripts/build_city.py` → `mova/data/city.json` (138 nodes, 170 edges, 34 named
  roads, 32 POIs + home, 12 districts, river + 5 bridges, B1–B5, M1/M2). Planar by construction.
- Bus rides follow street paths; configurable home; map payload with areas, river, districts and
  transit paths; new SVG renderer (constant-size labels with declutter, zoom/pan/reset buttons,
  layer toggles, coloured route legs, A/B pins).
- Tests: 50 passed (11 new city-graph tests); real-model acceptance 7/7 (49.5 s); browser check.
- Shared spec updated: brief §13 (agreed requirements addendum for Phases 3–6).

## 2026-12-09 — Phase 3: simulation clock and seeded traffic — PASS
- Simulation world owned by the MCP server: scenario (seed; random/demo/test), clock
  (play/pause/speed/advance/set time), immutable snapshots with revisions, persisted state (D-017).
- Seeded time-dependent traffic profiles (weekday peaks, lunchtime, weekend shopping, match day,
  night), ASD Avenue +40–60 % on weekday mornings; time-dependent routing; what-if departures;
  compare reuses cached values per revision (D-018).
- Dashboard clock bar, live traffic colours, stale-route notice; clock held during chat turns;
  revision-change note for follow-ups.
- Tests: 90 passed; real-model regression 9/9 (74.2 s); browser check.

## 2026-12-09 — Phase 4: multimodal transport and economics — PASS
- Economics module: car cost (base fuel, congestion fuel, operating cost, parking) with access and
  parking time; fares with explicit transfer discount; service hours and period headways; delay
  risk and reliability; new comparison categories and optional preference (D-019).
- Agent guards after real-model findings: unstated arguments dropped, stated constraints added,
  answer grounding check with one correction (D-020).
- Dashboard: cost and reliability columns, category tags, selected-route detail with legs and cost
  breakdown, constraints column only when used, no horizontal scrolling.
- Tests: 128 passed; real-model regression 11/11 (117.2 s); browser check.

## 2026-12-09 — Phase 5: agent behaviour and UI completion — PASS
- Disruptions in the world state (road closure, incident, line suspension) with dashboard controls,
  alert chips and map marking; deterministic revision suffix (D-021).
- `check_route` MCP tool; bounded replanning step when a route is blocked or delayed (D-021).
- Conversation task state and constraint memory across turns; suggested route call in the answer
  correction; deterministic grounded fallback; probability-claim check; session restore (D-022).
- Real-model findings fixed during the phase: model stopped after "route blocked" without a new
  plan; follow-up answered from history; English text detected as Turkish ("ı" with IGNORECASE).
- Tests: 147 passed; real-model regression 13/13 (225.7 s).

## 2026-12-09 — Phase 6: QA and final deliverables — PASS
- Category-claim check (fastest/cheapest/most reliable) added to the answer check; dashboard
  polish (route table height, feasible preselection, route-check notice, asset cache busting);
  `stop_mova.bat`; `scripts/package_source.py` (git-archive ZIP with audit) (D-023).
- Clean-environment test from the extracted ZIP: setup 72 s, 148 tests passed, launch, health,
  chat via MCP, clean stop.
- Final real-model regression 13/13; test report and results JSON generated from real runs.
- Deliverables: 4-page LaTeX report (PDF), 3-slide deck (PPTX + PDF), presentation guide, demo
  script with timed rehearsal, six genuine screenshots, known limitations, source ZIP.
- Open items for the group: member names, contributions, slide rehearsal.

## 2026-12-09 — Team information added (post Phase 6)
- Confirmed team composition added: `CONTRIBUTORS.md` (new, included in the source ZIP), report
  title block and §8 (roles and responsibilities table, shared responsibilities), slide footer,
  presentation guide, README. AI assistance disclosure unchanged. Report still 4 pages.

