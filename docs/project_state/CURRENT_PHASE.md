# Current Phase

**Approved scope:** Phase 0 and Phase 1 only. Phase 2 requires explicit user approval.

**Active phase:** Phase 1 — Local LLM + MCP vertical slice.

## Phase 1 acceptance criteria (user + brief)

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

Required tests: a multi-tool request, a no-tool request, an invalid or ambiguous request — with
the real Qwen3-4B model (no mocked model responses for acceptance).

Out of scope for Phase 1: full city (Phase 2), clock/seeded traffic (Phase 3), full multimodal
timetables (Phase 4).
