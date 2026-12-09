# Current Phase

**Approved scope so far:** Phase 0 and Phase 1 only.

**Status:** Phase 0 PASS · Phase 1 PASS — **stopped. Waiting for explicit user approval to start
Phase 2** (city graph and interactive map). Do not start Phase 2 without that approval.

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

## Next phase (pending approval): Phase 2 — City graph and interactive map

Stable irregular road graph (~100–150 nodes, ~20 POIs, configurable home), named roads,
intersections, connectors, graph validation, deterministic Dijkstra/A*, interactive map.
Pass: valid routes are calculated and displayed; connectivity checks pass.
