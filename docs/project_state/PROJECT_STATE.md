# Project State

_Last updated: 2026-12-09 — Phase 0 PASS, Phase 1 PASS, LLM optimisation PASS, Phase 2 PASS. Waiting for user approval before Phase 3._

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
| Argument-grounding guard (invented constraints rejected) | `mova/agent/grounding.py` | PASS (unit + real model) |
| Deterministic multimodal routing, constraints, comparison | `mova/domain/routing.py` | PASS (unit tests) |
| Location resolver (EN/TR, ambiguity, not-found suggestions) | `mova/domain/locations.py` | PASS (unit tests) |
| MCP server, 5 tools + 2 resources, structured errors | `mova/mcp_server/server.py` | PASS (protocol tests) |
| MCP client, stdio, runtime discovery | `mova/mcp_client/client.py` | PASS (protocol tests) |
| Ollama adapter, thinking dropped + sanitiser | `mova/llm/` | PASS (unit + real model) |
| Bounded agent loop, trace, guards | `mova/agent/` | PASS (mocked mechanics + real model) |
| Dashboard: map, route table, chat, MCP trace, health | `mova/web/` | PASS (browser check, real model) |
| Launch/setup scripts | `run_mova.bat`, `scripts/` | PASS (setup script run; `run_mova.bat` run on port 8766: env check OK, server up, `/api/health` ready) |
| Attribution policy | `.claude/settings.json`, `AGENTS.md` §7 | Applied (D-011) |

## Latest test evidence

- `pytest -q`: **50 passed** (domain, city graph, sanitiser, grounding guard, real MCP protocol,
  mocked agent mechanics).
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
