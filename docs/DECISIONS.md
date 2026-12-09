# Decisions Log

Append-only. To change a decision, add a new entry that supersedes the old one.

## D-001 — Repository and remote (2026-12-09)
- Local directory had no Git repository (only `MOVA_PROJECT_BRIEF.md`). Ran `git init -b main`
  and added `origin = https://github.com/ukis666/mova-urban-mobility-agent.git` (repository was
  empty, public, created by the user). Visibility unchanged, as instructed.
- `MOVA_PROJECT_BRIEF.md` is committed so that Codex can resume without conversation history.

## D-002 — Stack (2026-12-09)
- **Python 3.11.9** (installed; `py -3.11`). Virtual env in `.venv`.
- **MCP:** official MCP Python SDK **`mcp==2.3.0`**. In 2.x, FastMCP was renamed
  `mcp.server.mcpserver.MCPServer`; we use it for the server and `mcp.ClientSession` +
  `mcp.stdio_client` for the client. Transport: **stdio** (simplest, real JSON-RPC, no ports).
- **LLM access:** Ollama REST `/api/chat` via `httpx` (not the `ollama` Python package) to keep
  full control over the `think` flag and to drop the `thinking` field at the boundary.
- **Web UI:** **FastAPI + vanilla HTML/CSS/JS with an SVG map**, instead of the brief's suggested
  Streamlit + Plotly. Reasons: (1) the MCP client needs a long-lived async stdio session, which
  conflicts with Streamlit's rerun model; (2) play/pause clock animation and a live trace are
  simpler in plain JS; (3) no CDN or map tiles — everything is served locally; (4) no Node build
  step. The brief allows this ("reasonable default", not mandatory).
- Tests: `pytest` + `pytest-asyncio`.

## D-003 — Local model identity (2026-12-09)
- `qwen3:4b` (Ollama tag, digest `359d7dd4bcda…`, Q4_K_M, 4.0B, context 262144) is already
  installed; not re-downloaded.
- Its model blob `sha256:3e4cb1417446…` is identical to the registry tag
  `qwen3:4b-thinking-2507-q4_K_M`, i.e. **Qwen3-4B-Thinking-2507**, a thinking-only variant.
- Runs 100% on the AMD RX 6600M (8 GiB) through Ollama's Vulkan backend (ROCm reports the AMD
  driver as too old; Vulkan works).
- No other model is used. A second local model (`huihui_ai/qwen3.5-abliterated:9b`) exists on the
  machine but is not used by MOVA.

## D-004 — Thinking-output suppression (2026-12-09)
Evidence (probes against the real model, Ollama 0.40.13):
- `think:false` → `thinking` field is null **but reasoning is written into `content`**, ending
  with `</think>` and then the answer (e.g. 1,293 tokens for "say hello").
- An empty `<think>\n\n</think>` prefill (both as an assistant prefill via `/api/chat` and as a
  raw `/api/generate` prompt) does not stop the reasoning; the model keeps reasoning in plain text.
- `think:true` → reasoning goes to the separate `thinking` field; `content` is a clean answer.
- Tool calling works in both modes (`tool_calls` parsed correctly).

Decision:
- `MOVA_THINK_MODE=hidden` (default): send `think:true`, discard `thinking` at the adapter
  boundary, never log/persist/render it. `think:false` is requested only in mode `off`, intended
  for models that honour it. This satisfies "think:false where supported": it is not supported by
  the installed thinking-only model.
- Defence in depth: `sanitize_content()` strips `<think>` blocks / text before `</think>`.
- Trade-off: reasoning tokens still cost latency (seconds per LLM call).
- **Open option for the user (not done without approval):** pulling
  `qwen3:4b-instruct-2507-q4_K_M` (same Qwen3-4B family, non-thinking 2507 instruct variant,
  ~2.5 GB) would allow genuine `think:false` and lower latency. Switching is a config change
  (`MOVA_MODEL`, `MOVA_THINK_MODE=off`).

## D-005 — Ollama service availability (2026-12-09)
- The earlier `ollama --version` connection warning occurred because no Ollama server was
  running at that time (logs show the previous server run on 2026-11-01). The Ollama tray app
  started the server at 13:58:04 today; since then `127.0.0.1:11434` answers.
- Consequence: MOVA must not assume Ollama is running. `scripts/check_environment.py`,
  `run_mova.bat` and `/api/health` check reachability and model presence and print actionable
  errors ("start the Ollama app or run `ollama serve`").

## D-006 — Context window and generation options (2026-12-09)
- Ollama's VRAM-based default context is 4096 tokens, too small for tool schemas + tool results
  + hidden reasoning. MOVA sets `num_ctx=16384` and caps generation with `num_predict=4096`.
- Sampling follows Qwen's recommendation for thinking models: temperature 0.6, top_p 0.95,
  top_k 20. Tests may set `MOVA_LLM_SEED` for repeatability.

## D-007 — Phase 1 sample city (2026-12-09)
- Tiny fixed network (12 places, named roads, 2 bus lines, 1 metro line) in
  `mova/data/sample_city.json`, enough for walk / car / bus / metro / bus+metro options.
- Traffic is one fixed snapshot (Monday 08:15, labelled "Phase 1 static sample"). Seeded,
  time-dependent traffic is Phase 3.
- Route alternatives are produced by running time-minimising Dijkstra on a multimodal graph for
  several mode profiles (walk, car, walk+bus, walk+metro, walk+bus+metro), then de-duplicating and
  labelling fastest / cheapest / fewest transfers. Deterministic.

## D-008 — Agent loop bounds (2026-12-09)
- `MAX_STEPS=6` LLM tool rounds per user message; after that one final summarising call without
  tools. Identical repeated tool calls (same name + arguments) are not re-executed; the agent
  returns a structured "duplicate_call" observation instead.
- Conversation memory: user messages and final assistant answers per browser session (tool
  observations are not replayed into later turns in Phase 1).
