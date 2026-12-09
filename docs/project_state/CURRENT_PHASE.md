# Current Phase

**Approved scope so far:** Phases 0–1, the LLM performance optimisation, Phases 2–3 and **Phase 4**.
Approval policy (user, 2026-12-09): one phase per approval; stop after each phase and wait for
explicit approval before the next.

**Status:** Phase 0 PASS · Phase 1 PASS · LLM optimisation PASS (D-012, D-013) · Phase 2 PASS
(D-014–D-016) · Phase 3 PASS (D-017, D-018) · Phase 4 PASS (D-019, D-020) — **stopped. Waiting
for explicit user approval to start Phase 5** (agent behaviour and UI completion, brief §13.6–13.8).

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

## Next phase (pending approval): Phase 5 — Agent behaviour and UI completion

Per brief §13.6–13.8: structured answer validation and grounded fallback, constraint memory across
turns, preferences vs strict constraints, disruptions (road closure, unavailable service) that
invalidate a previous route and trigger replanning, demonstration of all five academic
categories, dashboard polish (route persistence across reload, map/chat/table synchronisation).
