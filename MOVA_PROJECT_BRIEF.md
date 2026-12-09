# MOVA — Master Project Brief & Execution Contract

**Project:** MOVA — MCP-Based Context-Aware Urban Mobility Agent  
**GitHub repository:** `mova-urban-mobility-agent`  
**Windows project root:** `C:\Users\Ulaş\Desktop\NLP_PROJECT`  
**Course:** CSE452 — Natural Language Processing  
**Primary coding agent:** Claude Code (Opus High)  
**Fallback/review agent:** Codex  
**Local model target:** Qwen3-4B via Ollama

This document is the single source of truth for implementation, phase planning, handoff, testing, and final deliverables.

---

## 0. First instructions

Read this document completely before editing files.

**Initial assignment: complete Phase 0 and Phase 1 only, then stop and report. Do not start Phase 2 until the user explicitly approves.**

Work in the exact project root above. Inspect the directory before writing anything. Preserve existing files and work. Detect the machine's actual CPU, RAM, GPU, Python version, Git status, GitHub CLI status, Ollama installation, and local model availability; do not assume hardware specifications.

Check existing Git history and remotes before initializing or changing anything. Never overwrite an existing remote, discard user changes, reset, or force-push. Do not publish a public repository without explicit approval. The intended repository slug is `mova-urban-mobility-agent`.

Use official installation and model sources. Do not expose tokens or credentials. Do not include model weights, secrets, virtual environments, caches, or machine-specific absolute paths in commits or the source ZIP.

Mark work accurately as **PASS**, **FAIL**, **BLOCKED**, or **NOT RUN**. Do not claim completion until acceptance checks actually pass.

## 1. Course requirements — mandatory

The CSE452 project handout requires an MCP-based agent that:

- Understands natural-language user requests.
- Determines steps needed to complete a task.
- Discovers tools exposed by an MCP Server.
- Dynamically selects and executes tools.
- Evaluates tool results and chooses subsequent actions.
- Tracks task state and determines completion.
- Produces a clear, meaningful final response.

The project must include at least one student-developed MCP Server with at least three distinct functional MCP tools, and an MCP Client that communicates through the MCP protocol.

Important restrictions:

- A prompt-only chatbot is insufficient.
- A fixed, predefined tool sequence is insufficient.
- The agent must invoke tools through MCP, not by directly calling ordinary Python functions.
- Evaluation prioritizes correct MCP integration, agent architecture, and dynamic decisions over application complexity.
- At least three distinct test scenarios are required, collectively covering single-tool tasks, multi-tool tasks, decisions based on intermediate results, no-tool requests, and failed/invalid requests.

Submission constraints:

- Report: PDF, maximum **five pages**.
- Source: ZIP or accessible GitHub repository; include agent, MCP Server, tools, dependencies, README, installation and execution instructions. Never include secrets.
- Presentation: maximum **three slides**.
- Presentation plus live demonstration: **five minutes total**.
- The working application and observable MCP calls/results must be demonstrated.
- The demo must show different decisions based on intermediate results.
- Every group member must actively contribute and understand the system.

The handout explicitly lists a **Travel Planning Agent** as an example topic, with route planning, budget calculation, and plan validation as example tools.

## 2. Project definition

MOVA is a conversational, local-LLM-powered urban mobility agent. A user describes a journey in natural language. The agent interprets origin, destination, time constraints, budget, and preferences; discovers and calls appropriate MCP tools; evaluates route alternatives; and explains its recommendation.

The fictional city contains an irregular street network, points of interest, time-dependent traffic, bus routes, and a metro line. It supports walking, private car, bus, metro, and multimodal journeys such as walking + bus + metro.

This is a **data-driven transport simulation and route-planning application**, not a physics simulation or real-world navigation service.

The chat interface is mandatory. Example requests:

- “Find the cheapest route from my home to the university.”
- “I need to arrive before 09:00. My budget is 15 credits.”
- “Compare bus and metro. I dislike traffic delays.”
- “Avoid transfers and keep walking below 800 metres.”
- “The bus route is disrupted. Re-evaluate my journey.”
- “Why did you recommend the metro instead of the bus?”

Support Turkish and English requests. Normally answer in the language used by the user. Preserve relevant conversation context across follow-up messages. Ask for clarification when an essential location or constraint is ambiguous; never silently invent a home or destination.

## 3. Functional scope

### 3.1 City and map

Target a medium-sized, coherent fictional city:

- About 20 named points of interest and one configurable home location.
- About 100–150 road graph nodes, adjusted to preserve visual quality and connectivity.
- Irregular city geometry, not a square grid.
- Main avenues, side streets, intersections, and connector roads.
- Named roads, districts, and landmarks.
- No live map tiles or external map API dependency.

Suggested POIs: university, hospital, city centre, shopping centre, bus terminal, metro stations, park, residential districts, and workplaces.

The road network must be connected enough for meaningful journeys. Validate reachability. Use an interactive local map; Streamlit + Plotly is a reasonable default. Avoid internet map tiles.

### 3.2 Simulation clock

Display the active simulation day and time. Let the user select a weekday/weekend day and starting time. Provide visible clock controls: play, pause, and time advance; add speed control if practical. Traffic and public-transport service must depend on simulation time, not only the computer's real clock.

### 3.3 Random but reproducible traffic

Traffic must vary between new simulation scenarios, but must remain plausible and reproducible.

Use:
1. Baseline traffic by road class/corridor.
2. Weekday/weekend profiles.
3. Time-of-day profiles, including morning/evening peaks.
4. Bounded scenario-specific random variation.
5. Optional disruptions only after the core model works.

Example design intent: ASD Avenue may be 40–60% busier than its baseline on weekday mornings; central roads may peak in the evening; shopping-centre roads may be busier on weekends. These are fictional simulation rules, not real-world claims.

Randomness rules:

- Generate a new seed for each new simulation scenario/fresh session.
- Show the scenario ID and seed in a diagnostics panel.
- Persist the active scenario so a browser refresh does not unexpectedly change traffic.
- Provide **Generate New Scenario** to create a new seed and traffic realization.
- Provide fixed-seed **Demo Mode** and **Test Mode**.
- The same seed, day, time, and configuration must reproduce the same traffic.
- Record seed and simulation time in test results.

Do not randomize the road topology on every launch. Keep the city network stable; vary traffic.

### 3.4 Transport modes and costs

Minimum modes: walking, private car, bus, and metro. A tram is optional only after all required functionality is complete.

Create local synthetic data for bus lines/stops, a metro line/stations, route geometry, schedules or headways, waiting times, transfer walking time, and fares.

The bus should normally be cheaper but more exposed to road traffic. The metro should normally cost more and be more predictable; road traffic must not affect metro travel in the same way as buses. Model service disruptions separately if needed.

Use clearly labelled **simulated fare credits**, not real-world fare claims. Keep fares in configuration/data files. Support combined bus + metro journeys where the network permits.

### 3.5 Route options

Return multiple feasible alternatives when possible. Show:

- Estimated total time and arrival time.
- Simulated fare.
- Walking distance.
- Number of transfers.
- Modes and journey legs.
- Traffic exposure.
- Delay variability or an explained reliability indicator.
- Which user constraints are satisfied or violated.

Support fastest, cheapest, most reliable/least delay-exposed, fewest transfers, budget limit, arrival deadline, walking limit, and mode preferences.

Do not invent reliability probabilities. If using a score/risk category, document its formula and label it as a simulation estimate. Never claim a budget/deadline is met unless the route engine verifies it.

### 3.6 Dashboard

Show an interactive city map, traffic-coloured roads, named POIs and home, selected route, alternative comparison, simulation clock/controls, chat, and a visible MCP trace. The trace should show tool names, arguments (secrets redacted), status, and concise results. Clearly label simulated information.

## 4. Architecture and MCP rules

Target architecture:

```text
User -> Conversational UI -> Local Qwen3-4B -> Agent Loop
     -> MCP Client -> Actual MCP Protocol -> Student MCP Server
     -> Simulation / Location / Traffic / Transit / Routing Services
     -> Local JSON or SQLite data
```

The LLM is responsible for intent, planning, tool selection, evaluating observations, replanning, termination, and final explanation.

The deterministic domain engines are responsible for exact routing, travel times, fares, transfers, traffic calculations, and constraint validation. **Do not use the LLM as the route calculator.**

Use the official Python MCP SDK or FastMCP; choose one and document it. The agent must discover tools at runtime, use their schemas, call them through MCP, inspect structured results, and decide whether to call another tool, ask a question, or finish.

Potential tools (implement only when functional):

- `get_simulation_context`
- `resolve_location`
- `get_traffic_conditions`
- `get_transit_options`
- `calculate_route_options`
- `compare_route_options`
- `check_disruptions`
- `validate_route_plan`
- `generate_new_scenario`

Forbidden shortcuts:

- No direct in-process Python function calls from the agent in place of MCP.
- No fake MCP trace.
- No universal fixed tool sequence.
- The UI must not bypass the MCP agent path for its main user-facing tasks.
- Domain functions may be called internally by MCP Server tool implementations.

Use structured tool outputs with stable IDs, explicit units, and useful error states for unknown locations, unreachable destinations, invalid constraints, unavailable services, and failed calculations.

Implement a bounded agent loop: receive request and task state; decide if tools are needed; discover/select tools; call via MCP; inspect observations; decide whether task is complete; otherwise replan or ask for clarification; stop safely after a documented maximum number of cycles.

## 5. Local model

Target **Qwen3-4B through Ollama**.

- No paid hosted LLM API.
- Check if Ollama and the model already exist before installing/downloading.
- Verify the exact official model tag and tool-calling support with the selected Ollama version.
- Inspect hardware and benchmark CPU/GPU execution; do not assume GPU compatibility.
- Test actual MCP tool calling, not just ordinary text generation.
- Measure latency and resource usage for representative requests.
- Do not silently switch models if Qwen3-4B fails; diagnose and report before proposing a replacement.
- Do not include model weights in Git or deliverables.

After initial setup/model download, the app should use local services and synthetic data without requiring external APIs at runtime.

## 6. Development phases

**Initial assignment: Phase 0 + Phase 1 only. Stop and wait for approval.**

### Phase 0 — Environment, repository, architecture

- Inspect the project directory and preserve contents.
- Check Git/GitHub CLI authentication without printing tokens.
- Inspect existing Git history/remotes; never overwrite a remote.
- Inspect Python, Ollama, Qwen3-4B, CPU, RAM, GPU, and relevant Windows tooling.
- Choose a minimal stack.
- Create project skeleton, `CLAUDE.md`, `AGENTS.md`, and shared state files.
- Document architecture, setup, and launch plan.

**Pass criteria:** accurate environment report, safe project skeleton, agent instructions and resume mechanism, no destructive Git/filesystem actions. Commit only after checks pass.

### Phase 1 — MCP + local LLM vertical slice

Build the smallest complete end-to-end version:

- Qwen3-4B running locally through Ollama.
- Student MCP Server and real MCP Client.
- Runtime tool discovery.
- At least three distinct functional MCP tools.
- Natural-language chat input.
- Tiny deterministic sample city/network.
- A route request that causes the LLM to choose and invoke MCP tools.
- Structured tool results returned to the LLM and evaluated.
- Natural-language final response.
- Visible MCP execution trace.
- One no-tool request and one invalid/ambiguous request test.

Required demonstration: “Find a route from my home to the university. Compare the cheapest and fastest options.” The LLM must discover tools, choose calls, receive route data through MCP, evaluate alternatives, and explain the result. Do not hard-code this as the only workflow.

Also test a no-tool request such as “Explain what a public-transport transfer means.”

**Pass criteria:** local model works; real MCP protocol works; discovery is observable; at least one multi-tool task completes; no-tool and invalid-input behavior work; tests/logs are saved; state files and commit are updated.

**STOP after Phase 1. Do not start Phase 2 until the user reviews and approves.**

### Phase 2 — City graph and interactive map

Build the stable irregular road graph, POIs, configurable home, named roads, intersections, connectors, graph validation, deterministic Dijkstra/A* routing, and interactive map.

Pass: valid routes are calculated and displayed; graph connectivity checks pass.

### Phase 3 — Clock and randomized traffic

Add day/time selection, clock controls, time profiles, bounded seeded randomness, new-scenario action, fixed-seed demo/test modes, bus traffic sensitivity, and metro independence from road traffic.

Pass: same seed/configuration reproduces results; new seed changes plausible traffic; travel times respond to traffic.

### Phase 4 — Multimodal transport

Add bus routes/stops/schedules/fares, metro/stations/schedules/fares, walking and transfers, private-car journeys, time-dependent multimodal routing, and fastest/cheapest/reliable alternatives. Enforce budget, deadline, walking, and transfer constraints.

Pass: at least one walking + bus + metro journey works; bus is cheaper but traffic-sensitive in the configured example; metro is more expensive and more predictable; results are calculated by deterministic engines.

### Phase 5 — Agent behavior and UI completion

Improve bilingual handling, context retention, dynamic tool selection, observation-driven replanning, disruption/error handling, grounded explanations, bounded retries, termination, and dashboard polish.

Pass: different requests lead to different tool choices; intermediate results can invalidate a route and cause a new plan.

### Phase 6 — QA and final deliverables

Run clean Windows setup/launch tests, unit/integration/real-model tests, rubric scenarios, real screenshot capture, LaTeX report, presentation, demo guide, source ZIP, and final clean-start verification.

Pass: all artifacts exist and match the tested implementation. Never fabricate screenshots, metrics, results, or claims.

## 7. Checkpointing and Claude/Codex handoff

Create and maintain:

```text
CLAUDE.md
AGENTS.md
docs/
  ARCHITECTURE.md
  DECISIONS.md
  TEST_PLAN.md
  project_state/
    PROJECT_STATE.md
    CURRENT_PHASE.md
    PHASE_LOG.md
    BLOCKERS.md
    RESUME.md
```

Checkpoint after each meaningful milestone, before long-running/risky operations, and at every phase boundary. If the interface exposes a reliable five-hour usage meter and it reaches 5% or less, immediately write a checkpoint and stop starting large tasks. If no reliable meter is exposed, do not pretend to know the percentage; checkpoint regularly and whenever the user asks.

`RESUME.md` must briefly state: current phase/subtask, last verified checkpoint, latest commit, working-tree/uncommitted status, last test results, blockers, and the exact next action/commands.

Claude and Codex must never edit the same working tree concurrently. Only one coding agent may be active at a time. Before taking over, read the relevant agent instructions, `RESUME.md`, `PROJECT_STATE.md`, `DECISIONS.md`, phase log, `git status`, latest commit, and test results. Do not repeat completed work or discard another agent's uncommitted changes. Never reset or force-push. Commit a phase only after its acceptance tests pass.

Use descriptive commits, for example:

- `chore: establish project skeleton and state tracking`
- `feat: add local LLM and MCP vertical slice`
- `feat: implement irregular city road graph`
- `feat: add seeded time-dependent traffic`
- `feat: add multimodal route planning`
- `feat: add agent replanning and route explanations`
- `docs: add report presentation and final deliverables`

## 8. Windows and Git workflow

Start with:

```powershell
Set-Location -LiteralPath 'C:\Users\Ulaş\Desktop\NLP_PROJECT'
```

Use Windows-compatible scripts and handle the non-ASCII character in the path correctly. Use Python `pathlib` for filesystem operations. Inspect existing Git state before initializing. If no remote exists, report status and ask before creating/publishing a remote. Public visibility requires explicit approval; private is the safe default if remote creation is approved.

The final user workflow should be simple, ideally:

```powershell
.\scripts\setup_windows.ps1
.\run_mova.bat
```

Document the actual script names. Launch scripts must show actionable errors rather than hiding failures.

## 9. Final deliverables

Keep working notes outside the final submission package. Put verified final artifacts under `deliverables/`:

```text
deliverables/
  source/MOVA_Source.zip
  report/MOVA_Report.tex
  report/MOVA_Report.pdf
  report/references.bib
  presentation/MOVA_Presentation.pptx
  presentation/MOVA_Presentation.pdf
  presentation/PRESENTATION_GUIDE.md
  presentation/DEMO_SCRIPT.md
  screenshots/01_dashboard.png
  screenshots/02_city_map_traffic.png
  screenshots/03_route_comparison.png
  screenshots/04_mcp_tool_trace.png
  screenshots/05_conversation_replanning.png
  testing/TEST_REPORT.md
  testing/TEST_RESULTS.json
  testing/KNOWN_LIMITATIONS.md
```

### Source ZIP

Include agent source, MCP Client/Server, tool implementations, domain engines, required synthetic data/configuration, dependency manifest, README, and Windows setup/run scripts.

Exclude virtual environments, caches, build artifacts, model weights, secrets, personal data, and machine-specific paths. Extract the ZIP to a clean temporary directory and verify the README instructions.

### LaTeX report

Write in English, maximum five pages. Include actual group-member information; problem/objective; agent architecture; MCP Server/tools; technologies and local model; test scenarios/results; advantages/limitations; and actual individual contributions. Do not invent names, results, metrics, or citations. Use genuine screenshots sparingly.

### Presentation

Maximum three slides and five minutes total including the live demo. Suggested structure:

1. Problem, MOVA, and architecture.
2. Local LLM, MCP integration, and dynamic agent loop.
3. Actual application, test evidence, and key result.

The guide must state what to say, exact demo commands/messages, expected MCP calls/results, timing, and a recovery plan. A backup recording/screenshot does not replace the required working live demo.

### Screenshots

Capture from the real running application. Do not fabricate or alter images to imply functionality. Capture dashboard, traffic map, route alternatives, MCP trace, and a conversation showing replanning.

## 10. Test plan

Cover all five handout categories, even though the minimum is three distinct scenarios:

1. Single-tool task: query simulation day/time or a road's traffic.
2. Multi-tool task: find the cheapest home-to-university route within a budget.
3. Intermediate-result decision: a bus route becomes disrupted/too slow and the agent re-evaluates.
4. No-tool request: answer a general conceptual question without MCP.
5. Failure/invalid request: unknown destination, unreachable route, invalid budget, or failed tool call.

Also test same-seed reproducibility, different-seed variation, weekday/weekend profiles, peak traffic, bus sensitivity, metro independence, budget/deadline validation, follow-up context, tool argument validation, and agent termination.

Use deterministic unit tests for routing/simulation. Also run integration tests with the real local Qwen3-4B model. Clearly distinguish mocked tests from real-model tests. Save the actual invoked tools and observations in the test report.

## 11. Definition of done

- [ ] Windows setup and launch work from a clean environment.
- [ ] Qwen3-4B runs locally through Ollama.
- [ ] Natural-language chat works in Turkish and English.
- [ ] Agent discovers tools through MCP.
- [ ] At least three distinct MCP tools work.
- [ ] Agent calls tools through MCP, not direct function calls.
- [ ] No-tool request works.
- [ ] Multi-tool route request works.
- [ ] Intermediate-result-driven replanning works.
- [ ] Invalid requests/tool failures are handled.
- [ ] Map, simulation clock, and traffic are visible.
- [ ] New scenarios vary traffic and remain reproducible by seed.
- [ ] Walking, bus, metro, and private-car options are represented.
- [ ] Route comparisons show relevant time, fare, transfer, walking, and risk data.
- [ ] All five required test categories are covered.
- [ ] Report is at most five pages.
- [ ] Presentation is at most three slides.
- [ ] Presentation + live demo is at most five minutes.
- [ ] Genuine screenshots are included.
- [ ] Source ZIP extracts and runs using the README.
- [ ] No secrets, model weights, or caches are submitted.
- [ ] Project state and resume files accurately reflect reality.

## 12. First report required

After reading this brief and inspecting the environment, report:

1. Confirmed project path.
2. Git/GitHub authentication status (never print tokens).
3. Existing repository/remote status.
4. Python, Ollama, Qwen3-4B, CPU, RAM, and GPU findings.
5. Minimal stack and compatibility concerns.
6. Phase 0 and Phase 1 plan.
7. Any genuine blocker requiring user input.

Then execute **Phase 0 and Phase 1 only**. At the end, report implemented files, commit hash, exact tests/results, whether real Qwen3-4B MCP tool calling passed, known issues, and the next smallest action. **Stop and wait for user approval before Phase 2.**

---

## 13. Agreed requirements addendum (2026-12-09)

Agreed with the user after Phase 1. These requirements **supplement and override** earlier
sections where they differ. Implementation status lives in `docs/project_state/`.

### 13.1 Phase approval policy
- One phase per approval. Work autonomously inside an approved phase (no routine questions),
  then update the state files, commit, push, report and **stop until the user approves the next
  phase**. This applies to Phases 3, 4, 5 and 6.

### 13.2 Local model and inference (done before Phase 2; see `docs/DECISIONS.md` D-012/D-013)
- Default model `qwen3:4b-instruct` (Qwen3-4B Instruct-2507, non-thinking) via Ollama (Vulkan,
  GPU). The Thinking variant `qwen3:4b` stays installed and selectable. No larger model without
  explicit user approval.
- Targets (warm model): simple requests < 5 s; multi-tool requests < 15 s preferred, 30 s upper
  target; no model reloads between ordinary requests. Measure, never assume.
- Never display, store or log reasoning; the chat shows only the final answer; the MCP trace
  (tool names, arguments, results, timings) stays visible and separate.

### 13.3 City (Phase 2)
- 100–150 road nodes, ≥ 20 meaningful POIs, one configurable home, multiple districts; main
  avenues, secondary roads, side streets, connectors, intersections, alternative routes, bus
  stops and metro stations; irregular (not grid) geometry with blocks, parks, river, landmarks.
- Visual road intersections must be graph intersections; every POI reachable; readable labels;
  working zoom, pan and reset; routes drawn along real road/transit geometry; bus and metro
  visually distinct; whole city visible on load without large empty margins or clipping.
- No physics engine, 3D engine or external map service.

### 13.4 Time and traffic (Phase 3)
- Visible day and time; weekday/weekend differences; morning and evening peaks; per-road and
  per-corridor profiles; play, pause, time advance and speed controls; Generate New Scenario;
  visible scenario ID and seed; fixed-seed Demo Mode and Test Mode.
- A new traffic realisation per fresh simulation session, composed of: road baseline ×
  day-of-week × time-of-day profile × bounded seeded variation (+ optional disruptions).
  Example: ASD Avenue ~40–60 % above baseline on weekday mornings 08:00–10:00 (intensity varies
  by seed but stays inside the configured band).
- No re-randomisation per tool call or browser refresh. Same seed + time + configuration → same
  world state. Route results carry a scenario ID and **revision** so one planning request never
  mixes incompatible traffic states.

### 13.5 Transport economics (Phase 4)
- Every mode needs real advantages and disadvantages; private cars must not dominate.
- **Car** (normally the most expensive for comparable urban trips), transparent configurable
  model: `car cost = base fuel (distance) + congestion fuel (delay) + destination parking +
  vehicle operating cost (distance)`. More traffic on the same route never lowers fuel use or
  cost; longer distance raises the distance components; heavy congestion raises time and fuel.
  Include parking/access time. Show a cost breakdown. Document all coefficients. Calibrate so
  cars are normally dearer than public transport, without dynamically manipulating costs to force
  a recommendation.
- **Bus:** cheap, congestion-sensitive, waiting time from frequency/headway, higher delay
  variability at peaks, transparent fares.
- **Metro:** dearer than bus, independent of road traffic on rail, predictable; walking access,
  waiting, transfers and service schedules apply; can be fastest in heavy congestion.
- **Walking:** free; time from distance and speed; unaffected by congestion; respects walking
  limits and deadlines. No artificial walking fees.
- **Multimodal:** walk+bus, walk+metro, walk+bus+metro, accounting for every leg, wait, walk,
  transfer and fare; any transfer discount explicit in configuration and breakdown.
- **Comparison categories:** fastest feasible, cheapest overall, cheapest motorised, most
  reliable, fewest transfers, least walking, best match for stated preferences. Recommendations
  must legitimately change with traffic, time and constraints (rush hour → metro may win; light
  traffic → car fastest but dearer; tight budget → bus; short trip → walk; late night → reduced
  transit) — as an emergent result of the engine.

### 13.6 Numerical and logical consistency (mandatory, Phases 4–5)
- Map, route engine, MCP results, comparison table and LLM answer use the **same authoritative
  route data**; no separate calculations per component.
- Each route has a stable ID and structured data: scenario ID and revision, departure and
  arrival, total duration, legs, geometry, distance, walking distance, transfers, fare, fuel and
  car-cost breakdown, traffic exposure, delay risk, satisfied and violated constraints. The UI
  renders these values directly.
- The assistant never invents times, fares, distances or arrivals; never presents a route that
  violates a mandatory constraint as feasible; explains why and the trade-offs; separates
  preferences from strict constraints; reports when nothing is feasible; asks when essential
  information is ambiguous; keeps constraints across turns; distinguishes estimates from
  guarantees; gives no unsupported on-time probabilities.
- Structured response validation and deterministic rendering of critical numbers where
  practical; on an inconsistent answer, a bounded correction attempt or a transparent grounded
  fallback built from verified route data. Validation must not replace LLM tool selection.
- Required automated tests: traffic monotonicity on the same road route; traffic-related car fuel
  and cost; metro independence from road congestion; walking time/distance consistency; fare and
  cost-component totals; arrival-time calculation; route connectivity; road-closure handling;
  transfer counting; budget, deadline and walking-limit compliance; cheapest/fastest
  classification; scenario reproducibility; different-seed variation; LLM grounding in MCP
  results; UI/map/chat consistency; no-feasible-route handling; examples where the recommended
  mode changes for a legitimate reason.

### 13.7 Agent behaviour (Phase 5)
- Keep and strengthen: natural-language requests, runtime MCP discovery, real MCP client–server
  protocol, dynamic tool selection by the local LLM, evaluation of intermediate results,
  observation-driven replanning, conversation/task state, bounded loops, termination and error
  handling, meaningful final answers. No direct domain calls from the LLM; no fixed tool order.
- Demonstrate all five academic categories (single-tool, multi-tool, decision on intermediate
  results, no-tool, failed/invalid). Especially show a changed traffic condition or unavailable
  transit service invalidating a previous route and the agent choosing another action.

### 13.8 Dashboard
- Single web app. Desktop: large map left, assistant right, route comparison and MCP history
  panels, simulation day/time and scenario controls on top; map and chat synchronised.
- No unnecessary horizontal scrolling; readable comparison values; loading/execution states;
  no duplicate submissions; actionable errors; clear selected route; inspectable alternatives;
  real model and MCP status; professional and responsive. English UI, docs, report and slides.

### 13.9 Final deliverables (Phase 6)
- `deliverables/`: `MOVA_Source.zip` (code, MCP client/server, tools, synthetic data,
  dependency manifests, README, Windows setup/launch/shutdown scripts; no weights, venvs,
  caches, secrets, logs or machine paths; verified by extracting into a clean folder and running
  the documented procedure); LaTeX sources + `MOVA_Report.pdf` (≤ 5 pages, English, real
  architecture/MCP integration/results/limitations, genuine screenshots, accurate references,
  actual group contributions — labelled placeholders if unknown, reported as open items);
  `MOVA_Presentation.pptx` + `.pdf` (≤ 3 slides, real screenshots, architecture, MCP agent
  behaviour, measured results); `PRESENTATION_GUIDE.md` and `DEMO_SCRIPT.md` (≤ 5 minutes total:
  launch commands, warm-up, fixed-seed demo, exact English prompts, expected tool calls, dynamic
  decisions, timing, failure recovery, likely questions with answers; timed rehearsal recorded).
- Genuine screenshots: dashboard, full map, traffic, multimodal comparison, car cost breakdown,
  conversation, MCP history, dynamic replanning. Save real results, benchmarks and limitations.
  Never fabricate.

### 13.10 Git
- Repository `https://github.com/ukis666/mova-urban-mobility-agent.git`; keep the attribution
  settings (no AI co-author trailers, no promotional branding); keep licences and academic
  disclosures; no history rewrites, no force-push, no credentials, personal data, model weights
  or unnecessary generated files.
