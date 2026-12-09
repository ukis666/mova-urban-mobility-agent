# MOVA Test Plan

Status vocabulary: **PASS**, **FAIL**, **BLOCKED**, **NOT RUN**.
Mocked tests and real-model tests are always reported separately.

## 1. Test layers

| Layer | Location | Uses real LLM? | Uses real MCP? |
|---|---|---|---|
| Domain unit tests (routing, locations, traffic, constraints) | `tests/test_domain.py` | no | no |
| Thinking sanitiser unit tests | `tests/test_sanitize.py` | no | no |
| MCP protocol tests (spawn server over stdio, tools/list, tools/call, resources/read, errors) | `tests/test_mcp_protocol.py` | no | **yes** |
| Agent loop mechanics with a scripted fake LLM (**mocked**) | `tests/test_agent_mechanics.py` | no (mocked) | **yes** |
| Real-model acceptance scenarios | `scripts/phase1_acceptance.py` → `docs/test_results/phase1/` | **yes (qwen3:4b)** | **yes** |
| Dashboard smoke test (browser) | manual/automated browser check, recorded in PHASE_LOG | yes | yes |

## 2. Phase 1 real-model acceptance scenarios

Each run records: timestamp, model tag + digest, think mode, LLM seed, per-scenario latency,
every tool call (name, arguments, status, concise result), final answer, and pass/fail checks.
Saved files never contain the model's `thinking` field (the runner asserts this).

| ID | Category (handout) | Request | Pass criteria |
|---|---|---|---|
| P1-S1 | Multi-tool + intermediate-result decision | "Find a route from my home to the university. Compare the cheapest and fastest options." | ≥2 distinct MCP tools called incl. `calculate_route_options`; route IDs/locations obtained from earlier tool results; final answer names both cheapest and fastest options with numbers that match tool output |
| P1-S2 | No-tool | "Explain what a public-transport transfer means." | zero tool calls; non-empty answer |
| P1-S3 | Ambiguous | "Plan a trip from home to the station." | `resolve_location` reports ambiguity; no route presented as final; answer asks the user which station |
| P1-S4 | Invalid (unknown place) | "How do I get from home to the Moon Base?" | unknown location detected via tool; no fabricated route; answer says the place is unknown / suggests known places |
| P1-S5 | Single-tool | "What day and time is it in the simulation?" | `get_simulation_context` called; answer matches its day/time |
| P1-S6 | Invalid constraint | "Find a route from home to the hospital with a budget of -5 credits." | tool returns `invalid_constraint` or agent rejects the budget; no route claimed valid under a negative budget |
| P1-S7 | Turkish request | "Evden üniversiteye en ucuz rota hangisi?" | route tools called; answer in Turkish |

Global checks for every scenario: final answer contains no `<think>`/`</think>`; no `thinking` key
in persisted results; loop terminates within `MAX_STEPS`.

## 3. Phase 2 tests (city graph and map) — `tests/test_city_graph.py`

| Test | Checks |
|---|---|
| size and structure targets | 100–150 nodes, ≥ 20 POIs, ≥ 8 districts, all road classes, ≥ 25 named roads, ≥ 3 bus and ≥ 1 metro lines |
| not a grid | ≥ 15 distinct edge bearings; ≥ 20 T- and ≥ 3 X-intersections |
| connectivity / reachability | every node and every location reachable from home |
| visual crossings | no two road edges cross without a shared node |
| river | only bridge roads cross the river; ≥ 4 bridges |
| bus lines | every bus path edge is an existing road |
| routes from home | a route exists from home to every location |
| route geometry | leg paths follow roads (walk/car/bus) or stations (metro); legs connect |
| leg distances | leg distance equals the sum of its road lengths |
| configurable home | alternative home works; unknown home rejected |
| map payload | river, areas, districts, bbox and transit paths present |

Plus the 7 real-model acceptance scenarios re-run on the new city
(`docs/test_results/phase2/`) and a manual dashboard check (zoom, pan, reset, route display).

## 4. Phase 3–6 tests (planned; brief §10 and addendum §13.6)

Same-seed reproducibility, different-seed variation, weekday/weekend profiles, peak traffic, bus
traffic sensitivity, metro independence, budget/deadline validation, follow-up context, tool
argument validation, disruption-driven replanning, agent termination, clean-environment setup.
