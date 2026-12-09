# Current Phase

**Approved scope so far:** Phases 0–1, the LLM performance optimisation, Phases 2–5 and **Phase 6**.
Approval policy (user, 2026-12-09): one phase per approval; stop after each phase and wait for
explicit approval before the next.

**Status:** Phase 0 PASS · Phase 1 PASS · LLM optimisation PASS (D-012, D-013) · Phase 2 PASS
(D-014–D-016) · Phase 3 PASS (D-017, D-018) · Phase 4 PASS (D-019, D-020) · Phase 5 PASS (D-021,
D-022) · Phase 6 PASS (D-023) — **all phases complete.** Team information is in place
(`CONTRIBUTORS.md`). Open items for the group: speaker assignment and their own timed slide
rehearsal.

## Phase 1 acceptance criteria (user + brief) — all PASS (see PROJECT_STATE.md for evidence)

1. Qwen3-4B running locally.
2. A real student-developed MCP Server.
3. A real MCP Client communicating through the MCP protocol.
4. Runtime MCP tool discovery.
5. At least three distinct functional MCP tools.
6. Natural-language user input.
7. Dynamic tool selection by the LLM.
8. Structured tool results returned to the LLM.
9. Evaluation of intermediate results.
10. A meaningful final response.
11. A visible, separate MCP execution trace.
12. Thinking output completely hidden.

## Completed: Phase 2 — City graph and interactive map (evidence in PROJECT_STATE.md)

Stable irregular road graph (~100–150 nodes, ~20 POIs, configurable home), named roads,
intersections, connectors, graph validation, deterministic Dijkstra/A*, interactive map.
Pass: valid routes are calculated and displayed; connectivity checks pass.

## Completed: Phase 3 — Clock and randomized traffic (evidence in PROJECT_STATE.md)

Day/time display and selection, play/pause/advance/speed, weekday/weekend and peak profiles per
road/corridor, bounded seeded variation, Generate New Scenario, scenario ID + seed + revision,
fixed-seed Demo/Test modes, persistence across refresh, time-dependent routing, reproducibility
tests.

## Completed: Phase 4 — Multimodal transport and economics (evidence in PROJECT_STATE.md)

Car cost model with breakdown and access/parking time, fares with transfer discounts, service
hours and period headways, delay risk/reliability, comparison categories and preferences,
budget/deadline/walking/transfer constraints, feasibility reporting, consistency tests, argument
completion and answer grounding check.

## Completed: Phase 5 — Agent behaviour and UI completion (evidence in PROJECT_STATE.md)

Disruptions (road closure, incident, line suspension) in the world state and dashboard;
`check_route` MCP tool and bounded observation-driven replanning; conversation task state and
constraint memory; suggested route call and deterministic grounded fallback; probability-claim
check; session restore after reload.

## Completed: Phase 6 — QA and final deliverables (evidence in PROJECT_STATE.md)

Category-claim check; clean-environment test from the source ZIP; final real-model regression
13/13; test report; 4-page report; 3-slide presentation with PDF; presentation guide and demo
script with a timed rehearsal; genuine screenshots; audited source ZIP.
