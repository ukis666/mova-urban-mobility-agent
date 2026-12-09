# MOVA — Live demo script (≈ 3 minutes of the 5-minute slot)

Timings are from the recorded rehearsal on 2026-12-09 (laptop: Ryzen 7 5800H, Radeon RX 6600M,
`qwen3:4b-instruct` via Ollama, Demo Mode seed 452, Monday 08:15). Model answers vary slightly
between runs; the tool calls and numbers below come from the route engine and repeat exactly
with the same seed.

## Before the presentation (≥ 10 minutes before, not on the clock)

```powershell
cd <extracted MOVA folder>
.\run_mova.bat
```

1. Wait for `[MOVA] Starting dashboard at http://127.0.0.1:8765`, open it in the browser (full screen,
   desktop width ≥ 1200 px).
2. The header must show a green dot, `qwen3:4b-instruct · Ollama … · MCP 6 agent tools + 1 dashboard`.
   The dashboard warms the model up at start; send one throw-away message (e.g. "hello"), then
   press **New chat**.
3. Simulation bar: mode **Demo (fixed)** → **Generate New Scenario**. Check the header shows
   `DEMO-452 · demo`, `Monday 08:15`, revision `DEMO-452/Mon-0815`, and no red disruption chip
   (press **Clear** in the disruption controls if there is one). Leave the clock paused.
4. Pre-select the disruption controls: type **Suspend line**, target **B1 · Bus 1 (Maple - University)**
   (do not press Apply yet).

## Demo steps

| # | Say / do | Type exactly | Expected MCP calls (trace panel) | Expected result | Rehearsal time |
|---|---|---|---|---|---|
| 1 | "A single-tool request." | `What day and time is it in the simulation?` | `get_simulation_context` | "Monday 08:15, weekday morning peak" | 6 s |
| 2 | "A route with a budget: the model must resolve both places, compute routes with the budget, and choose from the result." | `I only have 2.5 credits. How can I get from home to the university?` | `resolve_location` ×2, `calculate_route_options` with `max_fare_credits: 2.5` (sometimes an `answer_check` correction) | Bus 1: 26.9 min, arrives 08:42, 2.0 cr; walking 80.9 min, 0 cr. Table: ✓ budget only for Bus 1 and Walk; Bus 1 selected on the map. Click the **Car** row: cost breakdown 1.36 + 0.30 + 3.56 + 5.00 = 10.22 cr | 25 s |
| 3 | "Now a disruption from the dashboard." Press **Apply** (Suspend line B1). | — | (dashboard tool, not shown in the agent trace) | Red chip "line B1 suspended", revision ends in `/D1-…`, Bus 1 drawn faded on the map | — |
| 4 | "The agent re-checks the planned route through MCP and replans because the tool result says it is blocked." | `Bus 1 seems to have a problem. Does my route still work?` | `check_route` → **blocked: line B1 is suspended**, `replan_check` (rejected), `calculate_route_options` with the kept budget 2.5 | Orange note "Route check (MCP): blocked — line B1 is suspended"; within 2.5 credits only walking remains (80.9 min, arrives 09:36); table without Bus 1 options | 40–42 s |
| 5 | "A failure case: an unknown place." | `How do I get from home to the Moon Base?` | `resolve_location` → `not_found` | "There is no place called Moon Base …" | 7 s |
| 6 (if time) | "No tool needed." | `Explain what a public-transport transfer means.` | none | short explanation | 2 s |

Rehearsal total for steps 1–5 including the disruption click: **115 s** of waiting/typing.
With narration, plan **≈ 3 minutes**; slides take ≈ 2 minutes (see PRESENTATION_GUIDE.md).

Point at the **MCP execution trace** after steps 2 and 4: each entry shows the tool name, the
arguments the model chose and the structured result. `answer_check` / `replan_check` entries are
the agent's validation steps, not MCP calls.

## Recovery plan

| Problem | Action |
|---|---|
| Header dot red / "Ollama not reachable" | Start the Ollama app (tray), wait 5 s, reload the page. |
| First answer very slow (> 40 s) | Model was unloaded; keep talking about the architecture slide while it loads. Prevent by the warm-up message before the slot. |
| Step 2 answer shows "Verified result from the route engine …" | That is the grounded fallback (the model's draft had an unverified value). Say so: it demonstrates the answer check. Continue. |
| Step 4 model answers without `check_route` | Ask again: `Please check my route with check_route.` |
| Wrong numbers vs this script | Check the header revision is `DEMO-452/Mon-0815` (Demo mode, clock paused, no disruptions); fix and press **New chat**. |
| "MOVA is still answering" | Wait for the current answer; only one request runs at a time. |
| Browser/dashboard broken | `.\stop_mova.bat`, then `.\run_mova.bat` (≈ 10 s) and reload. |
| Everything fails | Show `deliverables/screenshots/05_conversation_replanning.png` and the test report while restarting. A screenshot does not replace the live demo; restart and retry. |

## After the demo

Press **Clear** (disruptions) and **New chat**. Stop with Ctrl+C or `.\stop_mova.bat`.
