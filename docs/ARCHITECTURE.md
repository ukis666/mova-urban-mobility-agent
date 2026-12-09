# MOVA Architecture

MOVA is a single local web application: an interactive city map (left) and a conversational
assistant powered by a local Qwen3-4B model (right). The assistant reaches all domain
capabilities through a student-developed MCP server, via a real MCP client.

## 1. Component view

```text
Browser (single dashboard page: map | chat | MCP trace | route comparison)
   │  HTTP/JSON (127.0.0.1:8765)
   ▼
FastAPI web backend  (mova/web/app.py)
   │  owns one MovaAgent + one MCP client session; serialises chat turns
   ▼
Agent loop  (mova/agent/agent.py)  ◄──►  Ollama adapter (mova/llm/ollama_client.py)
   │   bounded loop, task state,           HTTP /api/chat → qwen3:4b (local, GPU via Vulkan)
   │   trace recording                      drops `thinking`, sanitises content
   ▼
MCP client  (mova/mcp_client/client.py)   — official MCP Python SDK 2.x, ClientSession
   │  MCP protocol: JSON-RPC 2.0 over stdio (initialize, tools/list, tools/call, resources/read)
   ▼
MCP server process  (python -m mova.mcp_server)  — MCPServer (formerly FastMCP)
   │  tools validate arguments and return structured JSON with explicit units and error codes
   ▼
Deterministic domain engines (mova/domain/)
   city graph · location resolver · traffic model · multimodal router · simulation context
   ▼
Local synthetic data (mova/data/*.json)
```

The web backend reads map geometry and simulation context through MCP **resources**
(`mova://city/map`, `mova://simulation/context`). These are not exposed to the LLM as tools and
are not agent actions; they only feed the map and header. Every user-facing task (route
planning, comparison, explanation) goes through the agent → MCP path.

## 2. Responsibilities

| Layer | Responsible for | Not responsible for |
|---|---|---|
| Qwen3-4B (LLM) | intent, tool selection, argument filling, evaluating observations, asking clarifying questions, deciding completion, final explanation | computing routes, times, fares, constraint checks |
| Agent loop | message/task state, runtime tool discovery, executing tool calls via MCP, duplicate-call guard, step bound, trace | choosing tools (the LLM does) |
| MCP server | tool schemas and descriptions, argument validation, structured results/errors | language understanding |
| Domain engines | exact shortest paths, travel time, fares, transfers, traffic factors, constraint validation | natural language |

## 3. Agent loop (bounded)

```text
receive user message + conversation history
discover tools: tools/list via MCP  → convert input schemas to Ollama tool format
for step in 1..MAX_STEPS (default 6):
    LLM(messages, tools)  → final text  OR  tool calls
    if no tool calls: sanitise → final answer → stop (status=completed)
    for each tool call:
        unknown tool / duplicate call → structured error observation (no execution)
        else tools/call via MCP → structured JSON observation, recorded in trace
    append observations; the LLM evaluates them on the next step
if MAX_STEPS reached: one final LLM call without tools → summarise (status=max_steps)
```

The LLM may answer with zero tool calls (conceptual questions), ask a clarifying question when a
location is ambiguous (resolve_location returns `status: "ambiguous"`), or report an error when a
tool returns `ok: false`.

## 4. Thinking-output policy

- MOVA never renders, logs or persists model reasoning.
- The installed `qwen3:4b` is byte-identical to `qwen3:4b-thinking-2507-q4_K_M`, a thinking-only
  model: its template always opens `<think>`, so `think:false` does not stop reasoning (it then
  leaks into `content`). See `docs/DECISIONS.md` D-004 for the evidence.
- Therefore the adapter supports two modes (`MOVA_THINK_MODE`):
  - `hidden` (default for this model): sends `think: true` so Ollama routes reasoning into the
    separate `thinking` field, which the adapter discards immediately.
  - `off`: sends `think: false`; for models that honour it (e.g. an instruct variant).
- In both modes `sanitize_content()` removes any `<think>…</think>` block or text before a stray
  `</think>`. If nothing remains, the agent re-asks once for a final answer, then falls back to a
  fixed error message — reasoning is never shown.
- The **MCP execution trace** (tool name, arguments, status, duration, concise result) is a
  separate, factual log of protocol calls and is displayed in its own panel.

## 5. Data and determinism

- City topology is fixed data: `mova/data/city.json`, generated deterministically by
  `scripts/build_city.py` from hand-authored road polylines (138 nodes, 170 road edges, 34 named
  roads, 32 POIs + configurable home, 5 bus lines, 2 metro lines, river with 5 bridges). The
  builder computes every road crossing as an intersection node, joins T-junctions, attaches POIs
  to roads and routes bus lines along streets; `City.validate()` re-checks connectivity, bus
  segment continuity and that no two road edges cross without a shared node.
- Home is configurable: `simulation.home_location_id` in the data, overridable with
  `MOVA_HOME_LOCATION` (e.g. `loc_hillcrest_residences`); it becomes location `loc_home`.
- Simulation world (D-017): the MCP server owns the scenario (seed, mode random/demo/test) and the
  clock (day, time, play/pause, speed). Each calculation uses one immutable snapshot whose
  `revision` (`<scenario>/<Day>-<HHMM>`) is attached to every route and traffic result.
  Dashboard clock controls call the dashboard-only MCP tool `control_simulation`, which the agent
  never offers to the LLM; live road colours come from the resource `mova://traffic/current`.
- Traffic (D-018): road baseline × (1 + active day/time profile increases) or bounded seeded
  variation, hash-based (no global RNG), so the same seed, time and configuration always give the
  same factors. Routing evaluates each road at the time it is entered; metro and walking are
  unaffected.
- Economics (D-019): `mova/domain/economics.py` computes car costs (base fuel, congestion fuel,
  operating cost, parking) and access times, transit fares with explicit transfer discounts,
  time-dependent headways and service hours, and delay risk / reliability. Every option carries
  per-leg and total `cost_breakdown`s that sum exactly to `fare_credits` (total trip cost).
- Disruptions and re-validation (D-021): closures, incidents and line suspensions are world
  state; `check_route` re-validates an earlier route and returns `replan_with`; the agent
  enforces one bounded replanning step when a route is not valid.
- Conversation task state (D-022): the web layer keeps the current trip, constraints and route
  ids per session, passes them as a system note, restores the page after reload, and the agent
  falls back to a deterministic verified summary when an answer cannot be grounded.
- Agent guards (D-013, D-020): unstated arguments are removed, explicitly stated hard
  constraints are added, and the final answer's critical numbers are checked against the turn's
  evidence with one bounded correction attempt.
- The dashboard map is SVG rendered from the MCP resource `mova://city/map` (roads, transit
  paths, river/park/water areas, district labels). Strokes and labels keep a constant screen size;
  labels are decluttered by priority; zoom/pan/reset and layer toggles are client-side only.
- Simulated fares are "credits", not real prices.

## 6. Repository layout

```text
mova/
  config.py              settings from environment variables
  data/                  synthetic city data
  domain/                deterministic engines (city, locations, routing, economics, traffic model,
                         world = scenario/clock/snapshots, simulation context)
  mcp_server/            student MCP server (python -m mova.mcp_server)
  mcp_client/            MCP client wrapper (stdio)
  llm/                   Ollama adapter + thinking sanitiser
  agent/                 agent loop, prompts, trace model
  web/                   FastAPI app + static dashboard (vanilla JS, SVG map, no CDN)
scripts/                 setup, environment check, acceptance runner
tests/                   pytest: unit, MCP protocol, mocked loop mechanics, real-LLM (opt-in)
docs/                    architecture, decisions, test plan, project state, test results
```

## 7. Launch

`scripts/setup_windows.ps1` creates `.venv` and installs `requirements.txt`.
`run_mova.bat` checks Ollama/model availability and starts the dashboard on
`http://127.0.0.1:8765`. The web backend spawns the MCP server as a subprocess over stdio.
