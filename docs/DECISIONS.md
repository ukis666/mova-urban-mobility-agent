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

## D-017 — Simulation world: clock, scenarios and revisions owned by the MCP server (2026-12-09)

- The MCP server holds the single `World` (`mova/domain/world.py`): scenario (seed, mode), clock
  (day, minute, running, speed). Dashboard controls go through the dashboard-only MCP tool
  `control_simulation` (tool `_meta.audience = "dashboard"`); the agent filters it out of the
  tools offered to the LLM, so the model cannot change time or scenario.
- Every calculation uses one immutable `Snapshot`; its `revision` (`<scenario_id>/<Day>-<HHMM>`)
  is returned with every route and traffic result. Same seed + time + configuration → same
  revision → same numbers.
- Modes: `random` (new seed per fresh server session and per Generate New Scenario), `demo`
  (seed 452) and `test` (seed 20261209), both Monday 08:15; selected with `MOVA_SIM_MODE`.
  Tests and the acceptance runner use Test Mode. State is written to
  `runtime/simulation_state.json` (gitignored); `MOVA_SIM_RESUME=1` resumes it after a restart.
  A browser refresh never changes the scenario because it lives in the server.
- During a chat turn the web backend pauses a running clock and resumes it afterwards, so all
  tool calls of one request see one revision. If the revision changed since a conversation's
  previous turn, a system note tells the model that earlier numbers are outdated.
- `compare_route_options` reuses the exact cached options (and their revision) instead of
  recomputing on a newer state; mixed revisions produce a warning.

## D-018 — Time-dependent seeded traffic model (2026-12-09)

- `factor = baseline(road) × (1 + Σ active profile increases)`; outside profile windows a bounded
  seeded variation of ±4 % per 15-minute slot; night (22:00–06:00) × 0.93; never below 1.0.
- Profile increases are drawn once per (seed, profile, road) inside their band, with a small
  per-slot wobble clamped back into the band, and ramp linearly over 30 min at window edges.
  Example: ASD Avenue +40–60 % on weekday mornings 08:00–10:00 for every seed (tested for 25 seeds).
- Profiles (all fictional, in `scripts/build_city.py` → `traffic_model`): weekday morning and
  evening peaks on commuter corridors, weekday lunchtime in the centre, weekend shopping/leisure,
  Saturday match day on Stadium Road.
- Randomness is a SHA-256 hash of (seed, component, road, day, slot): no global RNG state, so
  values are reproducible and do not change when a tool is called again or the page is refreshed.
- Routing is time-dependent: each road's factor is taken at the time the vehicle enters it.
  Car and bus react to traffic; metro and walking do not. `departure_time` / `departure_day`
  evaluate the same scenario at another time (what-if, flagged `what_if: true`); the grounding
  guard rejects them unless the user mentioned that time/day.

## D-019 — Transport economics model (2026-12-09)

All coefficients are fictional, in simulated credits (cr), defined in `scripts/build_city.py`
(`CAR_COST_MODEL`, `PARKING_BY_KIND`, `TRANSIT_RULES`) and applied by `mova/domain/economics.py`.

- **Car cost** = base fuel (7.0 l/100 km × 3.0 cr/l) + congestion fuel (0.03 l per minute of
  traffic delay × 3.0 cr/l) + operating cost (0.55 cr/km) + destination parking (by destination
  type, e.g. city centre 6.0, university 5.0, hospital 4.0, residential permit 1.0, default 2.5).
  Components are rounded first, so the breakdown always sums to the total. **Car time** adds
  2 min origin access and the destination's parking-access time (1–7 min). More traffic on the
  same road route never lowers time, fuel or cost (tested on a fixed path).
- **Transit fares:** bus 2.0, metro 3.5 per boarding; every later boarding within 60 min gets a
  50 % transfer discount, shown as `transfer_discount_credits`.
- **Service:** 05:30–00:30; effective headway = line headway × period factor (weekday peaks 0.8,
  evening 1.5, late evening / after midnight 2.0, weekend daytime 1.25); waiting = headway / 2 at
  the boarding time; no transit between 00:30 and 05:30.
- **Delay risk** (possible extra minutes, an estimate, not a guarantee): car 0.5 × traffic delay;
  bus 0.8 × traffic delay + 0.15 × headway; metro 0.03 × ride minutes + 0.3 per boarding; walking
  0. Reliability = risk / total time: < 0.05 high, < 0.15 medium, otherwise low.
- **Categories:** fastest, cheapest, cheapest motorised, cheapest public transport, most
  reliable, fewest transfers, least walking, least traffic exposure (all options and feasible
  options), plus `best_match_route_id` for an optional stated `preference`.
- Calibration is static; no cost is adjusted to force a recommendation. Effects that emerge from
  the engine (tested): weekday peak → bus + metro fastest home → university; midday → car
  fastest but dearest; 2.5-credit budget → bus; short trip → walk; night → car or walk only.
  The car is dearer than the cheapest transit option for 954 of 972 location pairs (Demo state).
- `fare_credits` keeps its name for compatibility; it is the total trip cost of an option.

## D-020 — Argument completion and answer grounding check (2026-12-09)

Real-model testing showed the 4B model (a) inventing route arguments, (b) leaving out a budget
the user stated, which presented an over-budget car as viable, and (c) once answering a route
question with invented numbers and no route tool call. Guards in `mova/agent/` (they validate
arguments and answers; the model still chooses every tool call):

- Arguments the user never stated (D-013 rules, plus `departure_time` only with an explicit
  departure cue, `departure_day` and `preference`) are **removed and the call is executed**; the
  observation and trace list them. This replaces the earlier reject-and-retry, which led to
  repeated identical rejected calls. Calls differing only by `preference` count as duplicates.
- Hard constraints stated explicitly in the latest user message (budget, deadline, walking
  limit, transfers; English and Turkish patterns) that the model did not pass are **added**;
  the trace shows "added stated constraints ...".
- **Answer check:** clock times and numbers with time, cost or distance units in the final
  answer must appear in the turn's evidence (tool results, user messages, earlier answers;
  usual roundings allowed). Otherwise the answer is not sent and the model gets one correction
  request (tools still available); leftovers are reported as `grounding_warnings`. Shown in the
  trace as `answer_check` (not an MCP call). Full structured answer validation remains Phase 5.

## D-021 — Disruptions and route re-validation (2026-12-09)

- Disruptions are part of the MCP server's world state (`Snapshot.disruptions`): `road_closure`
  (cars and buses cannot use the road; walking can), `incident` (travel-time factor 1.0–4.0 on one
  road) and `line_suspension` (a bus or metro line does not run). At most 8 at a time; they are set
  from the dashboard through the dashboard-only `control_simulation` tool (`add_disruption`,
  `clear_disruptions`) and cleared with a new scenario. The revision gets a deterministic suffix
  (`/D<n>-<hash>`), so every result shows which disruption set it was computed under.
- Buses do not divert around a closed road (the stop pattern is fixed); a closed road removes
  that bus hop. Metro is unaffected by road closures and incidents.
- New agent-visible MCP tool **`check_route(route_id)`** re-validates a route the session
  calculated earlier on the current state: `blocked` (closed road on a car/bus leg, suspended
  line, or option no longer available), `delayed` (more than 15 % slower, or a stated constraint
  no longer met), `changed` (engine now uses another path) or `ok`, with previous vs current
  values, active disruptions, current best routes and `replan_with` arguments for a new plan.
- Observation-driven replanning (brief §13.7): if `check_route` reports a non-ok route and the
  model answers without calculating a new plan, the agent sends one bounded request to call
  `calculate_route_options` with `replan_with` (trace: `replan_check`). The model still chooses
  the calls.

## D-022 — Conversation task state and grounded fallback (2026-12-09)

- The dashboard keeps a task state per session (origin, destination, stated constraints, route
  ids, recommended route, departure, revision), built from the last route result. It is given
  to the model as a `[MOVA task state]` system note on follow-up turns, so "And to the hospital?"
  keeps the origin and constraints and `check_route` can be called with the right route id.
- Constraint memory: budget, walking and transfer limits stated in earlier user messages stay in
  force until changed or explicitly removed ("forget the budget", "bütçe önemli değil"); deadlines
  apply only to the message that states them. Missing ones are added to route calls (D-020).
- If the answer check finds unverified values and no route was computed, the correction request
  includes a suggested `calculate_route_options` call (locations resolved in the turn, completed
  from the task state, plus constraints). If values are still unverified after the one correction
  and a route result exists, the answer is replaced by a deterministic summary rendered from the
  verified route data (fastest / cheapest / most reliable / feasible, active disruptions), in the
  user's language, marked as a verified engine result (`fallback_used`).
- On-time probabilities are never produced by the engine; any percentage-probability claim in an
  answer is flagged by the answer check. Two claims are checked against the structured results:
  "the only option / no other route fits" when more than one option meets the constraints, and
  "this place does not exist" without a `resolve_location` not_found/ambiguous result (the latter
  gets a specific request to call `resolve_location`).
- Session restore: `GET /api/session` returns the session's messages, last routes and task
  state; the page restores the chat, route table and map after a reload.

## D-023 — Final deliverables and packaging (2026-12-09)

- `deliverables/source/MOVA_Source.zip` is built by `scripts/package_source.py` with `git archive`
  from the committed HEAD (refuses uncommitted tracked changes), so untracked local files,
  virtual environments, caches, runtime state and weights cannot enter it. Development working
  notes (`MOVA_PROJECT_BRIEF.md`, `AGENTS.md`, `CLAUDE.md`, `docs/project_state/`) stay in the
  repository only; the brief contains a machine-specific path. The script audits the ZIP for
  forbidden paths, required files and machine-specific paths.
- `stop_mova.bat` stops only a Python process listening on the MOVA port (and its MCP child).
- Test report (`scripts/build_test_report.py`) and slides (`scripts/build_presentation.py`) are
  generated from real results (`TEST_RESULTS.json`) so numbers match across report, slides and
  test report. python-pptx is a build-time tool only (not in `requirements.txt`); the PDF is
  exported by PowerPoint.
- Answer check extended with fastest/cheapest/most-reliable claim verification (English) after the
  Phase 5 browser finding; dashboard: route table preselects the best option within the stated
  constraints, the left column gives the route table more height, a route-check notice shows
  `check_route` results verbatim under the reply, and static assets carry a version query to
  avoid stale browser caches.
- Team composition (names, student IDs, departments, roles, responsibilities) confirmed by the
  user on 2026-12-09 and recorded in `CONTRIBUTORS.md`, report §8, the title block and the slide
  footer. The report presents assigned roles and responsibilities, not claimed individual work.
  The AI assistance disclosure is kept verbatim in the report and `CONTRIBUTORS.md`.

