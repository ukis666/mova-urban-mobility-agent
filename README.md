# MOVA — MCP-Based Context-Aware Urban Mobility Agent

CSE452 Natural Language Processing project. MOVA is a local, conversational urban-mobility agent:
a user describes a journey in natural language; a local **Qwen3-4B** model (via Ollama) discovers
and calls tools on a student-developed **MCP server** through a real **MCP client**, evaluates
route alternatives computed by deterministic engines, and explains its recommendation.

> **Status:** Phase 1 (local LLM + MCP vertical slice) on a tiny 12-place sample city. The full
> irregular city (Phase 2), simulation clock and seeded traffic (Phase 3) and full multimodal
> timetables (Phase 4) are not built yet. See `docs/project_state/PROJECT_STATE.md`.

## Features (Phase 1)

- Single dashboard: interactive SVG city map with traffic colours and the selected route (left);
  chat with the local Qwen3-4B assistant (right); route comparison table; separate **MCP execution
  trace** (tool, arguments, status, duration, structured result).
- Student MCP server (`mova-mobility`, official MCP Python SDK 2.x, stdio) with five tools:
  `get_simulation_context`, `resolve_location`, `get_traffic_conditions`,
  `calculate_route_options`, `compare_route_options`.
- Agent loop: runtime tool discovery (`tools/list`), LLM-driven tool selection, structured
  observations fed back to the LLM, clarification on ambiguity, bounded steps.
- Model reasoning is never shown or stored (see "Thinking output" below).
- English UI; accepts English and Turkish requests.

## Requirements

- Windows 10/11, Python 3.11
- [Ollama](https://ollama.com/download) with the model `qwen3:4b` (`ollama pull qwen3:4b`, ~2.5 GB)
- ~6 GB free VRAM recommended (tested on AMD RX 6600M 8 GB via Ollama's Vulkan backend); CPU-only
  works but is much slower.

## Setup and run (PowerShell, from the project root)

```powershell
.\scripts\setup_windows.ps1
.\run_mova.bat
```

Then open <http://127.0.0.1:8765>. If PowerShell blocks the script, run
`powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1`.

The Ollama server must be running (start the Ollama desktop app, or run `ollama serve`).
`run_mova.bat` checks this and the model before starting, and prints what to fix.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q                     # unit + real MCP protocol + mocked loop mechanics
.\.venv\Scripts\python.exe scripts\phase1_acceptance.py --seed 452   # real Qwen3-4B acceptance scenarios
```

Acceptance results are written to `docs/test_results/phase1/` (JSON + Markdown).

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `MOVA_MODEL` | `qwen3:4b` | Ollama model tag |
| `MOVA_THINK_MODE` | `hidden` | `hidden`: `think:true`, reasoning field discarded; `off`: `think:false` (only for models that honour it) |
| `MOVA_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama endpoint |
| `MOVA_NUM_CTX` | `16384` | context window |
| `MOVA_MAX_STEPS` | `6` | max tool rounds per message |
| `MOVA_LLM_SEED` | unset | sampling seed for repeatable tests |
| `MOVA_PORT` | `8765` | dashboard port |

## Thinking output

The installed `qwen3:4b` tag is Qwen3-4B-Thinking-2507, which always reasons; `think:false` does
not stop it (the reasoning then leaks into the answer text). MOVA therefore asks Ollama to put the
reasoning in its separate `thinking` field and drops that field immediately; a sanitiser removes
any leaked `<think>` content as a second safeguard. Only the final answer is displayed. Details:
`docs/DECISIONS.md` (D-004).

## Architecture

```text
Browser dashboard ── HTTP ──► FastAPI backend ──► Agent loop ◄──► Ollama (qwen3:4b, local)
                                                     │
                                                     ▼
                                     MCP client ══ MCP over stdio ══► MOVA MCP server
                                                                         │
                                                       deterministic city / routing / traffic engines
```

See `docs/ARCHITECTURE.md`. All times, fares and distances are computed by the route engine, not
by the LLM. Fares are simulated credits; the city is fictional.

## Repository layout

```text
mova/        application package (domain, mcp_server, mcp_client, llm, agent, web, data)
scripts/     setup_windows.ps1, check_environment.py, phase1_acceptance.py
tests/       pytest suite
docs/        architecture, decisions, test plan, project state, test results
```

## For coding agents

Read `AGENTS.md` (shared instructions) and `docs/project_state/RESUME.md` before making changes.
