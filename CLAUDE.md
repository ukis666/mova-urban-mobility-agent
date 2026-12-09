# CLAUDE.md

Claude Code instructions for MOVA. **Read `AGENTS.md` first — it is the canonical, shared
instruction set for Claude Code and Codex.** Everything there applies here.

## Session start

1. Read `docs/project_state/RESUME.md`, then the rest of the takeover checklist in `AGENTS.md` §1.
2. Confirm which phase is approved in `docs/project_state/CURRENT_PHASE.md`. Do not start an
   unapproved phase.
3. Run `git status` and confirm no other agent has uncommitted work in progress.

## Session end

1. Update `docs/project_state/RESUME.md` (phase/subtask, last checkpoint, latest commit,
   working-tree status, last test results, blockers, exact next commands).
2. Update `PROJECT_STATE.md` and append to `PHASE_LOG.md`.
3. Commit only verified work.

## Reporting style

Concise progress summaries, completed actions, real test evidence, and blockers. Do not include
internal reasoning or chain-of-thought in reports, commit messages, or docs.

## Key files

- `mova/mcp_server/server.py` — student MCP server (tools + resources).
- `mova/mcp_client/client.py` — MCP client (stdio transport, runtime discovery).
- `mova/agent/agent.py` — bounded agent loop (LLM ↔ MCP).
- `mova/llm/ollama_client.py`, `mova/llm/sanitize.py` — Ollama adapter; thinking suppression.
- `mova/domain/` — deterministic city, routing and traffic engines.
- `mova/web/` — FastAPI dashboard (map left, chat right, MCP trace).
