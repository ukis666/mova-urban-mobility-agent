# MOVA — MCP-Based Context-Aware Urban Mobility Agent

CSE452 Natural Language Processing project. MOVA is a local, conversational urban-mobility agent:
a user describes a journey in natural language; a local **Qwen3-4B** model (via Ollama) discovers
and calls tools on a student-developed **MCP server** through a real **MCP client**, evaluates
route alternatives computed by deterministic engines, and explains its recommendation.

> Status: under development. See `docs/project_state/PROJECT_STATE.md` for verified status.

Documentation: `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/TEST_PLAN.md`.
