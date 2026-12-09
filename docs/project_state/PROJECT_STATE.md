# Project State

_Last updated: 2026-12-09 — Phase 0 PASS, Phase 1 PASS, LLM optimisation PASS, Phase 2 PASS, Phase 3 PASS, Phase 4 PASS, Phase 5 PASS, Phase 6 PASS. All phases complete._

## Environment (verified 2026-12-09)

| Item | Finding | Status |
|---|---|---|
| Project root | `NLP_PROJECT` on the user's Desktop (path contains `ş`) | PASS |
| OS | Windows 11 Pro 10.0.26300 | PASS |
| CPU | AMD Ryzen 7 5800H, 8 cores / 16 threads | PASS |
| RAM | 15.4 GB total (~3.6 GB free at inspection time) | PASS (tight) |
| GPU | AMD Radeon RX 6600M 8 GiB + Radeon iGPU; Ollama uses Vulkan on the RX 6600M (ROCm disabled: "AMD driver is too old") | PASS (Vulkan) |
| Disk | ~215 GB free on C: | PASS |
| Python | 3.11.9 (`py -3.11`); uv also installed | PASS |
| Git / GitHub CLI | Git 2.55.0; gh 2.97.0 logged in as `ukis666` (keyring) | PASS |
| Remote | `origin` → `https://github.com/ukis666/mova-urban-mobility-agent.git` (public; visibility unchanged) | PASS |
| Ollama | 0.40.13 on `127.0.0.1:11434`; started on demand by the tray app (D-005) | PASS |
| Model (default) | `qwen3:4b-instruct` (ID `0edcdef34593`) = Qwen3-4B Instruct-2507 Q4_K_M, non-thinking, `think:false`; 100% GPU at num_ctx 8192 (3.9 GB loaded) | PASS (D-012) |
| Model (kept) | `qwen3:4b` (ID `359d7dd4bcda`) = Qwen3-4B Thinking-2507; selectable with `MOVA_THINK_MODE=hidden` | available |
| GPU backend | Ollama Vulkan; ROCm unsupported for gfx1032 on Windows (falls back to CPU); flash attention cannot be disabled in Ollama and slows long prompts on this GPU → prompts kept short | measured (BENCHMARK_SUMMARY.md) |

## Components

| Component | Location | Status |
|---|---|---|
| Repo skeleton, agent instructions, state files | root, `docs/` | PASS |
| City "Northgate": 138 nodes, 170 road edges, 34 named roads, 32 POIs + configurable home, 12 districts, river + 5 bridges, bus B1–B5, metro M1/M2; generator + validation (planarity, reachability, bridges) | `scripts/build_city.py`, `mova/data/city.json`, `mova/domain/city.py` | PASS (Phase 2 tests) |
| Interactive SVG map (areas, river, road classes, transit, POIs, declutter, zoom/pan/reset, layer toggles, route geometry) | `mova/web/static/` | PASS (browser check) |
| Argument-grounding guard (invented constraints and what-if times rejected) | `mova/agent/grounding.py` | PASS (unit + real model) |
| Simulation world: scenario (seed, random/demo/test), clock, snapshots + revisions, persistence | `mova/domain/world.py` | PASS (Phase 3 tests) |
| Disruptions (road closure, incident, line suspension) in world state + dashboard controls | `mova/domain/world.py`, `routing.py`, `web/static` | PASS (Phase 5 tests + browser) |
| `check_route` MCP tool; bounded observation-driven replanning | `routing.check_route`, `server.py`, `agent.py` | PASS (unit, MCP, mocked + real model P5-S2) |
| Conversation task state, constraint memory, suggested route call, grounded fallback, session restore | `web/app.py`, `agent/grounding.py`, `agent/fallback.py` | PASS (unit + real model P5-S1) |
| Transport economics: car cost breakdown + access/parking time, fares with transfer discount, service hours and period headways, delay risk/reliability, comparison categories, preferences | `mova/domain/economics.py`, `routing.py` | PASS (Phase 4 tests + real model) |
| Agent guards: unstated arguments dropped, stated constraints added, answer grounding check with one correction | `mova/agent/grounding.py`, `answer_check.py`, `agent.py` | PASS (unit + real model) |
| Seeded time-dependent traffic profiles; time-dependent routing; what-if departures | `mova/domain/traffic_model.py`, `routing.py` | PASS (Phase 3 tests + real model) |
| Dashboard clock bar (day/time, play/pause, speed, advance, set time, scenario modes, Generate New Scenario, scenario/seed/revision), live traffic colours, stale-route notice | `mova/web/` | PASS (browser check) |
| Deterministic multimodal routing, constraints, comparison | `mova/domain/routing.py` | PASS (unit tests) |
| Location resolver (EN/TR, ambiguity, not-found suggestions) | `mova/domain/locations.py` | PASS (unit tests) |
| MCP server, 5 agent tools + 1 dashboard-only tool + 3 resources, structured errors | `mova/mcp_server/server.py` | PASS (protocol tests) |
| MCP client, stdio, runtime discovery | `mova/mcp_client/client.py` | PASS (protocol tests) |
| Ollama adapter, thinking dropped + sanitiser | `mova/llm/` | PASS (unit + real model) |
| Bounded agent loop, trace, guards | `mova/agent/` | PASS (mocked mechanics + real model) |
| Dashboard: map, route table, chat, MCP trace, health | `mova/web/` | PASS (browser check, real model) |
| Launch/setup scripts | `run_mova.bat`, `scripts/` | PASS (setup script run; `run_mova.bat` run on port 8766: env check OK, server up, `/api/health` ready) |
| Attribution policy | `.claude/settings.json`, `AGENTS.md` §7 | Applied (D-011) |

## Latest test evidence

- Phase 6 (final): `pytest -q` **148 passed**; real-model regression **13/13**
  (`docs/test_results/phase6/acceptance_20261209_185344_final`, 233.5 s total, slowest single
  request 24.3 s); clean-environment test from the source ZIP (setup 72 s, 148 passed, health ok,
  chat via MCP 18.3 s, clean stop); timed demo rehearsal in Demo Mode (6.2 s, 24.8 s, 42 s, 7 s).
  Summary: `deliverables/testing/TEST_REPORT.md`.

### Phase 5 evidence (historical)

- `pytest -q`: 147 passed (adds 16 Phase 5 tests, 1 MCP and 1 mocked-agent replanning test).
- Phase 5 real-model regression (Test Mode, 13 scenarios incl. multi-turn P5-S1/P5-S2):
  13/13 PASS (`acceptance_20261209_180613_phase5_agent`, 225.7 s total, max 51.3 s); the earlier run `acceptance_20261209_175926_phase5_agent` (11/13) is kept as a genuine failure record (P1-S4 declared a place unknown without checking; P4-S1 said walking was the only option within budget), which led to the claim checks in D-022 (`docs/test_results/phase5/`).
- Dashboard: fastest route home → university (Bus 1 + M1) → dashboard suspends B1 → "Does my route still work?" → `check_route` blocked → `replan_check` → `calculate_route_options` → new options explained (29 s); alert chip and revision suffix shown; after a page reload the chat, route table and map route are restored. Screenshot `docs/test_results/phase5/dashboard_phase5_line_suspension_replanning.jpg`.

### Phase 4 evidence (historical)

- `pytest -q`: **128 passed** (adds 23 economics/consistency tests and 15 agent-guard tests).
- Phase 4 real-model regression (Test Mode): see `docs/test_results/phase4/` — final run
  `acceptance_20261209_173617_phase4_economics.{json,md}`: **11/11 PASS**, 117.2 s total, max
  20.9 s (answer check corrected one invented Turkish answer). The first Phase 4 run
  (`acceptance_20261209_171631_phase4_economics`, 10/11) is kept: in P1-S7 the model answered
  with invented numbers without calling the route tool, which led to the answer check (D-020).
- Dashboard (browser): budget + deadline query → invented `departure_time` dropped, stated budget
  added, one route call, only the feasible option recommended; car detail row shows legs, access
  and parking time and the cost breakdown (10.22 cr = 1.36 + 0.30 + 3.56 + 5.00); no horizontal
  scrolling; New chat clears routes. Screenshot
  `docs/test_results/phase4/dashboard_phase4_budget_deadline_car_costs.jpg`.

### Phase 3 evidence (historical)

- `pytest -q`: **90 passed** (adds 39 simulation tests: reproducibility, seed variation, profile
  bands, clock, revisions, scenarios, persistence, time-dependent routing, compare consistency;
  plus agent tests for the hidden dashboard tool, revision note and what-if grounding).
- Phase 3 real-model regression (`qwen3:4b-instruct`, Test Mode seed 20261209, Monday 08:15)
  `docs/test_results/phase3/acceptance_20261209_163338_phase3_clock.{json,md}`: **9/9 PASS**
  (7 Phase 1 scenarios + P3-S1 what-if 18:00 + P3-S2 ASD Avenue traffic), 74.2 s total, max 23.0 s.
- Dashboard (browser): set Saturday 15:00 → road colours and revision change; play at 900× →
  clock advances 15 min/s; Demo scenario survives a page refresh; chat while running → clock held
  during the turn, route tagged with its revision, clock resumes; stale notice after a 15-min
  slot change; follow-up after +1 h recalculated at the new revision. Screenshot
  `docs/test_results/phase3/dashboard_phase3_clock_demo_peak.jpg`.

### Phase 2 evidence (historical)

- `pytest -q` at Phase 2: 50 passed.
- Phase 2 real-model acceptance (`qwen3:4b-instruct`, new city)
  `docs/test_results/phase2/acceptance_20261209_160908_phase2_city.{json,md}`: **7/7 PASS**,
  49.5 s total, max 15.7 s per request.
- LLM optimisation: `docs/test_results/benchmarks/BENCHMARK_SUMMARY.md` (7/7 in 45.4 s vs 346.5 s
  with the Thinking model).
- Dashboard (browser, 1440×900): whole city visible on load; wheel/drag/+/−/reset work; real
  query "home → university" → 3 MCP calls (+1 rejected ungrounded call), 17 s; selected route
  and alternatives drawn along streets/tracks; screenshot `docs/test_results/phase2/dashboard_phase2_metro_route.png`.

### Phase 1 evidence (historical)

- `pytest -q` at Phase 1: 37 passed.
- Real-model acceptance `docs/test_results/phase1/acceptance_20261209_144214.{json,md}`:
  **7/7 PASS** (seed 452). An earlier identical run also passed 7/7 but saved nothing because of
  a false-positive guard (D-010).
- Dashboard: real query in the browser → 3 MCP tool calls, route table + map highlight + trace
  rendered, 90 s.

## Phase 1 acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Qwen3-4B running locally | PASS | Ollama 0.40.13, 100% GPU |
| 2 | Student-developed MCP server | PASS | `mova/mcp_server/server.py` |
| 3 | Real MCP client over MCP protocol | PASS | stdio JSON-RPC, protocol 2025-11-25 |
| 4 | Runtime tool discovery | PASS | `tools/list` at every turn (trace step 0) |
| 5 | ≥3 distinct functional tools | PASS | 5 tools |
| 6 | Natural-language input | PASS | chat UI + acceptance prompts |
| 7 | Dynamic tool selection | PASS | different tool sets per scenario (0–3 calls); S6 took different valid paths across runs |
| 8 | Structured results returned to LLM | PASS | JSON tool messages; mocked test asserts it |
| 9 | Evaluation of intermediate results | PASS | S3 ambiguity → clarification; S4 not_found → no route; S6 invalid_constraint → explanation |
| 10 | Meaningful final response | PASS | grounded numbers checked in S1/S7 |
| 11 | Visible, separate MCP trace | PASS | dashboard trace panel |
| 12 | Thinking output hidden | PASS | `thinking` dropped; 0 leaks; no reasoning in saved results |

## Phase 2 acceptance

| Requirement | Status | Evidence |
|---|---|---|
| 100–150 nodes, ≥ 20 POIs, configurable home, districts | PASS | 138 nodes, 32 POIs, 12 districts; `test_size_and_structure_targets`, `test_home_location_is_configurable` |
| Avenues, streets, side streets, connectors, intersections, alternatives | PASS | all classes; 5 bridges and parallel corridors; `test_not_a_grid` |
| Irregular, not a grid | PASS | ≥ 15 edge bearings; screenshot |
| Connected; all POIs reachable | PASS | `test_graph_connected_and_all_locations_reachable`, `test_every_poi_pair_from_home_has_a_route` |
| Visual intersections = graph intersections | PASS | `test_visual_crossings_are_graph_intersections`; `City.validate()` |
| Routes follow road/transit geometry | PASS | `test_route_geometry_follows_roads_and_tracks`, `test_leg_distances_match_road_lengths`; browser |
| Bus and metro visually distinct; labels readable | PASS | line colours, dashed bus lines, metro casing; constant-size decluttered labels (browser) |
| Zoom, pan, reset; whole city visible on load | PASS | browser check |
| Deterministic routing; valid routes calculated and displayed | PASS | `test_routing_is_deterministic`; dashboard |
| Existing dashboard/chat preserved | PASS | real-model acceptance 7/7 on the new city |

## Known limitations (current)

- Static traffic snapshot; no clock, seeds or scenarios yet (Phase 3).
- Transport costs are the Phase 1 model (fuel + parking only for cars); the agreed economics
  model is Phase 4 (brief §13.5).
- Metro track drawn as straight segments between stations.
- Multi-tool requests take ~15 s (borderline for the preferred 15 s target).
- Final answers are terse; comparison explanations will be improved in Phase 5.
- Conversation memory keeps user/assistant text only; follow-up questions were not part of the Phase 1 tests.
