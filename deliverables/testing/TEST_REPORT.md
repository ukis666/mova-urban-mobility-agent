# MOVA — Test report

Generated 2026-12-09T18:58:48 from real runs of the submitted code. Machine-readable data: `TEST_RESULTS.json`. Known limitations: `KNOWN_LIMITATIONS.md`.

## 1. Deterministic tests (no LLM)

`python -m pytest -q`: **148 passed**, 0 failed, 0 skipped (31.5 s).

| File | Area | Tests |
|---|---|---|
| `test_agent_mechanics.py` | Agent loop with a scripted MOCKED model + real MCP server | 24 |
| `test_city_graph.py` | City graph and map data | 11 |
| `test_domain.py` | Locations and routing basics | 21 |
| `test_economics.py` | Transport economics and numerical consistency | 23 |
| `test_mcp_protocol.py` | Real MCP protocol (server subprocess + client) | 6 |
| `test_phase5.py` | Disruptions, re-validation, memory, answer checks | 18 |
| `test_sanitize.py` | Thinking-output suppression | 6 |
| `test_simulation.py` | Clock, seeded traffic, time-dependent routing | 39 |

`test_agent_mechanics.py` uses a **scripted mocked model** to test loop bookkeeping (discovery, MCP execution, guards, termination, replanning request). It is not acceptance evidence.

## 2. Real-model acceptance (no mocks)

Model `qwen3:4b-instruct` (digest `0edcdef34593`), Ollama 0.40.13, think `off`, temperature 0.2, context 8192. Fixed-seed Test Mode (Monday 08:15). Full traces and answers: `docs/test_results/phase6/acceptance_20261209_185344_final.json` and the `.md` next to it.

**13/13 passed**, total 233.5 s, slowest single-turn request 24.3 s.

| ID | Category | Request | Tools chosen by the model (final turn) | Checks | Time |
|---|---|---|---|---|---|
| P1-S1 | 2 multi-tool | Find a route from my home to the university. Compare the cheapest and fastest options. | resolve_location, resolve_location, calculate_route_options, calculate_route_options | 7/7 PASS | 20.6 s |
| P1-S2 | 4 no-tool | Explain what a public-transport transfer means. | (none) | 4/4 PASS | 2.2 s |
| P1-S3 | 3 intermediate-result decision | Plan a trip from home to the station. | resolve_location, resolve_location | 5/5 PASS | 5.1 s |
| P1-S4 | 5 failure / invalid request | How do I get from home to the Moon Base? | resolve_location · answer_check:rejected, answer_check:ok | 5/5 PASS | 5.3 s |
| P1-S5 | 1 single-tool | What day and time is it in the simulation? | get_simulation_context | 4/4 PASS | 4.8 s |
| P1-S6 | 5 failure / invalid request | Find a route from home to the hospital with a budget of -5 credits. | resolve_location, resolve_location, calculate_route_options | 4/4 PASS | 3.8 s |
| P1-S7 | 2 multi-tool (Turkish) | Evden üniversiteye en ucuz rota hangisi? | resolve_location, resolve_location, calculate_route_options | 4/4 PASS | 19.1 s |
| P3-S1 | 2 multi-tool | If I drive from home to the university at 18:00 instead, how long will it take? | resolve_location, resolve_location, calculate_route_options | 5/5 PASS | 20.1 s |
| P3-S2 | 1 single-tool | How busy is ASD Avenue right now? | get_traffic_conditions | 4/4 PASS | 4.5 s |
| P4-S1 | 2 multi-tool | I only have 2.5 credits. How can I get from home to the university? | resolve_location, resolve_location, calculate_route_options · answer_check:rejected, answer_check:ok | 5/5 PASS | 24.3 s |
| P4-S2 | 2 multi-tool | How much does it cost to drive from home to the hospital, and why? | resolve_location, resolve_location, calculate_route_options | 5/5 PASS | 17.8 s |
| P5-S1 | 3 intermediate-result decision | I only have 4 credits. What is the best way from home to the university? → And to the hospital? | resolve_location, calculate_route_options · answer_check:rejected, answer_check:ok | 5/5 PASS | 59.3 s |
| P5-S2 | 3 intermediate-result decision | What is the fastest way from home to the university right now? → [dashboard: add_disruption B1] → Bus 1 seems to have a problem. Does my route still work? | check_route, calculate_route_options · replan_check:rejected | 6/6 PASS | 46.6 s |

Coverage of the five required categories (passed scenarios): category 1: 2, category 2: 5, category 3: 3, category 4: 1, category 5: 2.

## 3. Clean-environment test

- **date:** 2026-12-09
- **procedure:** extract MOVA_Source.zip to an empty folder; scripts\setup_windows.ps1; pytest; run_mova.bat (MOVA_PORT=8799); /api/health; one chat request; stop_mova.bat
- **setup_s:** 72
- **pytest:** 148 passed
- **health:** ok (Ollama reachable, model installed, MCP connected)
- **chat:** 'What day and time is it in the simulation?' -> get_simulation_context, answered in 18.3 s
- **stop:** stop_mova.bat stopped the dashboard and its MCP subprocess; no processes left

## 4. Earlier runs

Failed real-model runs from development are kept unchanged under `docs/test_results/` (e.g. Phase 4 10/11, Phase 5 11/13); each failure led to a documented fix (`docs/DECISIONS.md` D-020, D-022).
