# Phase Log

Append-only, newest last.

## 2026-12-09 — Phase 0 (Claude Code)
- Inspected project root: only `MOVA_PROJECT_BRIEF.md` existed; no Git repository.
- Verified Python 3.11.9, Git 2.55.0, gh 2.97.0 (authenticated), Ollama 0.40.13, `qwen3:4b`.
- Hardware: Ryzen 7 5800H, 15.4 GB RAM, RX 6600M 8 GiB (Ollama Vulkan, 100% GPU offload).
- Diagnosed the earlier Ollama connection warning (server not running at that time; D-005).
- Probed thinking behaviour: `think:false` leaks reasoning into content for this thinking-only
  model; selected `hidden` mode (D-004).
- `git init -b main`; `origin` set to the user's repository.
- Created `.venv` and installed pinned dependencies (MCP SDK 2.3.0, FastAPI, httpx, pytest).
- Created agent instructions, architecture, decisions, test plan and state files.
- Result: **PASS** (no destructive Git/filesystem actions).

## 2026-12-09 — Phase 1 (Claude Code)
- Implemented the vertical slice: sample city + deterministic multimodal router (`mova/domain/`),
  MCP server with 5 tools and 2 resources (`mova/mcp_server/`), stdio MCP client with runtime
  discovery (`mova/mcp_client/`), Ollama adapter with thinking suppression (`mova/llm/`), bounded
  agent loop with trace (`mova/agent/`), FastAPI dashboard (`mova/web/`), `run_mova.bat`,
  acceptance runner (`scripts/phase1_acceptance.py`).
- MCP SDK 2.3.0 API differences handled (FastMCP → `MCPServer`). pytest async-generator fixtures
  broke anyio cancel scopes; tests now open the MCP client inside each test.
- `pytest -q`: 37 passed.
- Real qwen3:4b acceptance: run 1 — 7/7 PASS but report not saved (false-positive guard, D-010);
  run 2 — 7/7 PASS, saved as `docs/test_results/phase1/acceptance_20261209_144214.{json,md}`.
  P1-S6 took different valid paths across runs (tool-side rejection vs model-side rejection).
- Dashboard verified in the browser with a real query (3 MCP calls, route table, map highlight,
  trace). Layout fixed for short viewports. `run_mova.bat` verified (env check → server → health OK).
- User instruction mid-phase: disabled automatic commit/PR attribution (`.claude/settings.json`),
  added the commit convention to AGENTS.md §7 (D-011). Phase 0 commit trailer left as is
  (published history; correction procedure in RESUME.md).
- Result: **PASS**. Stopped before Phase 2, awaiting user approval.
