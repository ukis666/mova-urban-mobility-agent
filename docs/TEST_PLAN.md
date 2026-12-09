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

## 4. Phase 3 tests (clock, scenarios, traffic) — `tests/test_simulation.py`

| Area | Test |
|---|---|
| Reproducibility | same seed → identical factors; same seed → identical route options |
| Variation | different seeds differ on most roads; all factors stay in 1.0–2.6 (20 seeds) |
| Profiles | ASD Avenue +40–60 % on weekday mornings for 25 seeds; weekday vs weekend; evening peak; weekend shopping; night reduction; Saturday match day; `explain()` lists active profiles |
| Clock | play/pause/speed with a fake clock, week rollover, invalid actions rejected |
| Revisions | reading never changes the revision; advance changes it; same time → same revision |
| Scenarios | random mode draws new seeds; Demo/Test fixed; explicit seed; persistence + resume |
| Routing | car and bus slower at peak than at night; metro and walk unchanged; scenario + what-if tags |
| Consistency | compare uses the cached values the user saw; mixed revisions warn |
| Agent | dashboard-only tool hidden from the LLM; revision-change note placement; what-if grounding |

Real-model regression (`scripts/phase1_acceptance.py`, Test Mode) adds **P3-S1** (what-if
departure at 18:00: tool called with `departure_time`, result tagged what-if, answer quotes the
car time) and **P3-S2** (current ASD Avenue traffic level).

## 5. Phase 4 tests (economics and consistency) — `tests/test_economics.py`

| Area | Test |
|---|---|
| Car costs | components and formula; total = sum; monotonic in traffic delay and distance; same fixed road path at peak vs midday vs night (time, fuel, cost); access and parking time included |
| Calibration | car dearer than the cheapest transit option for ≥ 90 % of pairs |
| Transit | explicit transfer discount; headway by period; service hours; no transit at night |
| Walking | free, no traffic, time = distance / speed |
| Consistency | for 7 pairs × all options: fare = Σ legs = Σ breakdown, time = Σ legs, arrival time, transfers, walking, delay risk, connected legs |
| Categories | fastest / cheapest / most reliable / least walking / cheapest motorised |
| Brief Phase 4 pass | walk + bus + metro journey; bus cheaper but traffic-sensitive, metro dearer and predictable |
| Constraints | checks match values; no-feasible-option report; preference best match; invalid preference |
| Emergent changes | peak → rail; midday → car fastest but dearest; tight budget → bus; short trip → walk; night → car |
| Agent guards | answer check (supported/unsupported, roundings, locale formats); correction loop; unstated args dropped and executed; stated constraints added; departure vs deadline times |

Real-model regression adds **P4-S1** (2.5-credit budget → within-budget recommendation) and
**P4-S2** (car cost explanation quoting the total and its components).

## 6. Phase 5 tests (agent behaviour) — `tests/test_phase5.py`, `test_mcp_protocol.py`, `test_agent_mechanics.py`

| Area | Test |
|---|---|
| Disruptions | deterministic revision suffix and clearing; invalid kinds/targets/factors rejected; closure reroutes car and removes bus hops; suspension removes the line; metro and walking unaffected by road incidents |
| Re-validation | `check_route` ok / blocked (closure, suspension) / delayed (incident, deadline no longer met); closed roads on a fixed car path |
| MCP | `check_route` discovered; route blocked after `add_disruption` over the real protocol; unknown route id error |
| Agent (mocked model) | blocked route → one `replan_check` request with arguments → recalculation, no B1 options |
| Memory | budget persists, is overridden and cleared across turns (EN/TR); deadlines do not persist |
| Answer quality | probability claims flagged; fallback summary contains only engine values, in the user's language; task-state note content |

Real-model multi-turn scenarios: **P5-S1** follow-up "And to the hospital?" keeps the 4-credit
budget; **P5-S2** fastest route → dashboard suspends Bus 1 → "Does my route still work?" →
`check_route` blocked → new plan calculated and explained.

## 7. Phase 6 tests (final QA)

- Category-claim check unit test (`test_phase5.py::test_category_claims_match_route_summary`).
- Final real-model regression (13 scenarios, all five categories): `docs/test_results/phase6/`.
- Clean-environment test: source ZIP extracted to an empty folder → `scripts\setup_windows.ps1`
  → pytest → `run_mova.bat` → `/api/health` → one chat request → `stop_mova.bat`.
- Timed demo rehearsal in Demo Mode (seed 452) in the browser; genuine screenshots captured.
- Summary for submission: `deliverables/testing/TEST_REPORT.md` and `TEST_RESULTS.json`.
