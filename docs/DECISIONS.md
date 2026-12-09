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

## D-009 — Dashboard scope in Phase 1 (2026-12-09)
- One page: SVG map + route comparison (left), chat + MCP trace (right), header with simulation
  day/time, scenario ID and seed, and Ollama/MCP health.
- Play/pause, time advance and **Generate New Scenario** are not shown as working controls in
  Phase 1 (the header says "Clock controls: Phase 3") rather than adding non-functional buttons.
- The route table and map highlight are filled from the structured result of the agent's own
  `calculate_route_options` MCP call (taken from the trace), so the UI does not bypass the agent.
- Map geometry/context come from MCP resources (`mova://city/map`, `mova://simulation/context`).

## D-010 — Acceptance-run hygiene (2026-12-09)
- `scripts/phase1_acceptance.py` asserts that no `thinking` *key* and no `<think>` markers exist in
  the saved report. (The first version searched for the string `"thinking"` and falsely tripped on
  the model capability list `["completion","tools","thinking"]`; that run passed 7/7 scenarios but
  saved nothing. The guard was corrected to check keys and the suite was re-run.)
- Observed: the thinking model occasionally returns empty content with no tool call (e.g. P1-S6,
  run 1). The loop's one-time "final answer" nudge recovered it; this costs latency.

## D-011 — Commit attribution policy (2026-12-09, user instruction)
- Automatic attribution disabled for this repository in `.claude/settings.json`:
  `attribution.commit = ""`, `attribution.pr = ""`, `attribution.sessionUrl = false`. User-level
  settings were left unchanged. Codex follows the same rule via `AGENTS.md` §7.
- Commits use concise conventional messages with no `Co-Authored-By` trailer or promotional footer.
  No AI branding in the app, README, report or slides. Required third-party licenses and any
  course-mandated academic disclosure of AI-tool use are kept.
- Existing history: Phase 0 commit `74eef1c` (already pushed to the public `origin/main`) contains
  a `Co-Authored-By` trailer. It is left unchanged because removing it requires rewriting
  published history and a force-push, which the project rules forbid without explicit approval.
  Safe correction procedure, if the user approves it, is documented in
  `docs/project_state/RESUME.md` ("Optional: attribution correction").

## D-012 — Model and inference configuration (2026-12-09, user-directed optimisation)
- **Model:** `qwen3:4b-instruct` (Ollama ID `0edcdef34593`; GGUF metadata Qwen3 4B Instruct-2507,
  Q4_K_M) replaces `qwen3:4b` (Thinking-2507) as the default. It is a genuine non-thinking model,
  so `think=false` is sent (`MOVA_THINK_MODE=off`); the sanitiser and the `thinking`-field drop stay
  in place as defence in depth. The thinking model remains installed and selectable via
  `MOVA_MODEL=qwen3:4b MOVA_THINK_MODE=hidden`.
- **Runtime:** Ollama with its Vulkan backend (already 100 % GPU). ROCm is unsupported for this
  GPU on Windows; llama.cpp direct with flash attention off was measured but not adopted
  (second runtime, slower generation). Details: `docs/test_results/benchmarks/BENCHMARK_SUMMARY.md`.
- **Settings:** num_ctx 8192, temperature 0.2, top_p 0.95, top_k 20, num_predict 1024,
  keep_alive 30m, model warm-up at dashboard start.
- **Prompt size:** prompt processing time grows super-linearly with prompt length on this
  GPU/backend, so the model receives a compact view of route results (same numbers, no map
  geometry, plus "highlights" naming fastest/cheapest options). The dashboard still receives the
  full authoritative result.
- Measured: 7/7 acceptance, 45 s total (was 346 s); multi-tool ~15 s; simple 2–4 s.

## D-013 — Argument-grounding guard (2026-12-09)
- The instruct model tends to fill optional route constraints with invented values (budget 10,
  deadline 18:00). `mova/agent/grounding.py` checks `calculate_route_options` constraint arguments
  against the user's messages in the conversation; unsupported ones are **not executed** and the
  model receives `ungrounded_constraint` as the observation, then decides how to continue. The
  rejection appears in the MCP trace. This guards inputs only; tool choice remains the model's.
- Optional parameters are shown to the model without `anyOf [T, null]` / `default: null`
  (optionality is expressed by `required`).

## D-014 — Phase 2 city: generated from authored polylines (2026-12-09)
- The city ("Northgate", fictional) is authored in `scripts/build_city.py` as named road
  polylines, POIs, districts, areas and transit stop lists, and compiled into
  `mova/data/city.json` (committed; deterministic; no randomness). Re-run the builder after
  editing the spec. The Phase 1 file `sample_city.json` was removed.
- Planarity by construction: every geometric crossing becomes a shared node, road ends near a
  road are T-joined, long sections get shape nodes (560 m), POIs are attached to the nearest road.
  River crossings are only allowed on roads flagged as bridges. Result: 138 nodes, 170 edges,
  34 named roads, 32 POIs + home, 12 districts, 5 bridges.
- `City.validate()` and `tests/test_city_graph.py` re-check: connectivity, all POIs reachable,
  no crossing without a node, bridges, bus paths on existing roads, leg geometry and distances.
- Location IDs, route IDs, error codes and the MCP tool contract are unchanged.

## D-015 — Bus lines follow street paths; configurable home (2026-12-09)
- A bus line stores its stops plus one road-node path per pair of consecutive stops
  (`segments`). A ride between two stops sums the road edges (traffic-sensitive) and adds one
  dwell; the leg's `path` contains every road node so the map draws the real street geometry.
  Metro runs station-to-station on its own track (independent of road traffic).
- Home: `simulation.home_location_id` (default `loc_maple_residences`), overridable via
  `MOVA_HOME_LOCATION`; the loader adds `loc_home` with the home aliases (EN/TR).

## D-016 — Map rendering (2026-12-09)
- Vanilla SVG, no map service. Strokes are screen-constant (`vector-effect: non-scaling-stroke`),
  markers and labels are re-scaled on every zoom to a constant screen size, and labels are
  decluttered by priority (home and major POIs first; street names only when zoomed in). The view
  fits the city extent to the panel's aspect ratio; zoom is clamped (≈700 m to 1.6× the city).
- Controls: wheel/drag, +/−/reset buttons, double-click reset, layer toggles (traffic, bus,
  metro, labels). Selected routes draw each leg along its path in the line's colour; walking
  dotted; alternatives faint; A/B pins at origin and destination.
