# Current Phase

**Approved scope so far:** Phases 0–1, the LLM performance optimisation and **Phase 2**.
Approval policy (user, 2026-12-09): one phase per approval; stop after Phase 2 and wait for
explicit approval before Phase 3.

**Status:** Phase 0 PASS · Phase 1 PASS · LLM optimisation PASS (D-012, D-013) · **Phase 2 in
progress.**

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

## Current phase: Phase 2 — City graph and interactive map

Stable irregular road graph (~100–150 nodes, ~20 POIs, configurable home), named roads,
intersections, connectors, graph validation, deterministic Dijkstra/A*, interactive map.
Pass: valid routes are calculated and displayed; connectivity checks pass.
