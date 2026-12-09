# AGENTS.md — Shared instructions for coding agents (Codex, Claude Code)

This file is the canonical instruction set for any coding agent working on MOVA.
`CLAUDE.md` points here. The master specification is `MOVA_PROJECT_BRIEF.md`.

## 1. Before you write anything (takeover checklist)

Only one coding agent may work in this tree at a time. Before taking over, read, in order:

1. `docs/project_state/RESUME.md` — where work stopped and the exact next action.
2. `docs/project_state/PROJECT_STATE.md` — verified status of every component.
3. `docs/project_state/CURRENT_PHASE.md` — active phase, scope and acceptance criteria.
4. `docs/DECISIONS.md` — decisions you must not silently reverse.
5. `docs/project_state/BLOCKERS.md` and `docs/project_state/PHASE_LOG.md`.
6. `MOVA_PROJECT_BRIEF.md` — full specification (phases, rules, deliverables).
7. `git status`, `git log --oneline -10`, and the latest file in `docs/test_results/`.

Do not repeat completed work. Never discard another agent's uncommitted changes.

## 2. Phase gate

Work proceeds in phases 0–6 defined in the brief (§6) and the agreed addendum (§13).
**One phase per approval:** do not start a new phase without explicit user approval. Inside an
approved phase work autonomously; at its end update the state files, commit, push, report and
stop. `CURRENT_PHASE.md` states which phase is approved.

## 3. Hard rules

- English everywhere: UI, prompts, tool descriptions, errors, docs, comments, report, slides.
  The app accepts Turkish and English requests and answers in the user's language.
- The agent must call tools **through MCP** (real client ↔ real server over stdio). Never call
  domain functions directly from the agent or the UI for user-facing tasks. MCP server tools
  may call domain functions internally.
- No fixed tool sequence. The LLM decides which tools to call based on observations.
- The LLM never calculates routes, times or fares. Deterministic engines in `mova/domain/` do.
- Never fabricate traces, test results, screenshots, metrics or citations.
- Local model only: `qwen3:4b` via Ollama. Do not substitute or download another model without
  explicit user approval (see `docs/DECISIONS.md` D-003/D-004).
- **Thinking output must never be shown or stored.** The Ollama `thinking` field is dropped at
  the adapter boundary (`mova/llm/ollama_client.py`); content is sanitised
  (`mova/llm/sanitize.py`). The MCP execution trace (tool name, args, status, concise result) is
  not reasoning and may be shown.
- Mark status honestly: PASS / FAIL / BLOCKED / NOT RUN. Untested work is not complete.
- Git: never reset, rebase published history, force-push, or overwrite the `origin` remote.
  Commit a phase only after its acceptance checks pass. Check for secrets before pushing.
- Never commit secrets, `.venv/`, caches, model weights, or machine-specific absolute paths in
  code.
- Use `pathlib` for paths; the project path contains a non-ASCII character (`ş`).

## 4. Environment

- Windows 11, Python 3.11 in `.venv` (create with `scripts/setup_windows.ps1`).
- Ollama at `http://127.0.0.1:11434`. The Ollama server is started on demand by the Ollama
  tray app; it is **not** guaranteed to be running. Check with `python scripts/check_environment.py`.

## 5. Common commands (PowerShell, from the project root)

```powershell
.\scripts\setup_windows.ps1                      # create .venv and install requirements
.\.venv\Scripts\python.exe scripts\check_environment.py   # verify Ollama, model, MCP
.\.venv\Scripts\python.exe -m pytest -q          # unit + MCP protocol tests (no LLM)
.\.venv\Scripts\python.exe scripts\phase1_acceptance.py   # real Qwen3-4B acceptance run
.\run_mova.bat                                   # start dashboard at http://127.0.0.1:8765
```

## 6. Checkpointing

Update `RESUME.md` and `PROJECT_STATE.md` after each meaningful milestone, before risky or
long operations, at every phase boundary, and before ending a session. Append to
`PHASE_LOG.md`. Record new decisions in `DECISIONS.md` (append-only; supersede, don't delete).

## 7. Commit style and attribution policy (applies to Claude Code and Codex)

- Conventional commits, concise and technical: `<type>: <imperative summary>` (types: `feat`,
  `fix`, `docs`, `test`, `refactor`, `chore`), optional short body describing the technical
  change. Example: `feat: add local LLM and MCP vertical slice`.
- One verified phase per commit (small follow-up fix commits are fine).
- **No `Co-Authored-By` trailers, no "Generated with …" footers, no session links, and no
  promotional AI branding** in commit messages, PR descriptions, the application UI, README,
  report or presentation. Claude Code enforces this via `.claude/settings.json`
  (`attribution.commit = ""`, `attribution.pr = ""`, `sessionUrl = false`); Codex must follow the
  same rule manually.
- Keep required third-party license notices (e.g. dependency licenses) and any academic disclosure
  of AI-tool use that the course requires; such a disclosure belongs in the report's
  methodology/contribution section, written factually, not as branding.
- Never rewrite published history to change attribution without explicit user approval
  (see `docs/DECISIONS.md` D-011).
