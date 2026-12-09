# MOVA — Presentation guide (5 minutes total: 3 slides + live demo)

Files: `MOVA_Presentation.pptx` / `.pdf` (3 slides, speaker notes included), `DEMO_SCRIPT.md`.
Team: Ulas Sahin (220610027), Volkan Yilmaz (220610006), Serkan Gurbuz (230611003), Emirhan
Keven (220610037); roles in `CONTRIBUTORS.md`. Speakers are not assigned yet: fill in the
`[member]` cells below. Every member should be able to answer questions on the whole system.

## Timing plan

| Time | Part | Speaker |
|---|---|---|
| 0:00–0:40 | Slide 1 — problem, MOVA, architecture | [member] |
| 0:40–1:30 | Slide 2 — local LLM, MCP integration, dynamic agent loop | [member] |
| 1:30–2:00 | Slide 3 — real system, test evidence, key result | [member] |
| 2:00–4:45 | Live demo (DEMO_SCRIPT.md steps 1–5) | [member] |
| 4:45–5:00 | Closing sentence | [member] |

## What to say

**Slide 1 (40 s).** "MOVA plans trips in a simulated city from English or Turkish requests. The
course asks for an MCP agent, so the core is the architecture: our own MCP server owns the city,
the clock, the traffic and disruptions; the agent discovers its six tools at runtime over MCP and
the local Qwen3-4B model decides which to call. The model never calls Python functions directly,
and the dashboard uses the same MCP server. Everything runs locally on this laptop."

**Slide 2 (50 s).** "The loop: discover tools, let the model pick tools and arguments, call them
through MCP, feed back the structured result, repeat — at most six steps. There is no fixed tool
order: the middle column shows real decisions from our tests — one tool, no tool, three tools
with a budget, a not-found stop, and replanning with check_route. A 4B model makes mistakes, so
the agent checks arguments and answers: numbers and claims must match tool results, otherwise it
asks once for a correction or shows a verified summary."

**Slide 3 (30 s).** "This is the real dashboard after a bus line was suspended: check_route
reported the route as blocked and the model calculated a new plan. Results: 13 of 13 real-model
scenarios across all five required categories, 148 deterministic tests, and a clean install from
the ZIP in 72 seconds. Let me show it live."

**Closing (15 s).** "So MOVA's decisions come from tool results, not from a script: when a tool
result invalidates the plan, the agent replans. Thank you."

## Likely questions

| Question | Answer |
|---|---|
| How is this different from a chatbot with functions? | Tools live in a separate MCP server process and are discovered with `tools/list` at runtime; the agent only sees their schemas. Calls go over MCP JSON-RPC (stdio). The dashboard reads the same server through MCP resources. |
| Is the tool sequence fixed? | No. The model chooses tools per request; the trace shows different tool sets for different requests (0, 1, 2–3 tools, check_route + replan). The agent only validates. |
| What do the guards do exactly — isn't that cheating? | They never choose tools or write numbers. They remove arguments the user never stated, add limits the user did state, reject answers whose numbers/claims are not in tool results (one retry), require a new plan after a blocked route, and enforce a step limit. If the answer is still unverifiable, a deterministic summary of the tool result is shown and labelled as such. |
| Why Qwen3-4B and not a bigger model? | Course requirement for a local model; it fits the 8 GB laptop GPU (≈ 3.9 GB VRAM). The instruct (non-thinking) variant was 7× faster than the thinking variant with the same pass rate. |
| How is the traffic random but reproducible? | Each scenario has a seed; traffic factors are derived deterministically from seed, road, day and time, with weekday/weekend and peak profiles. Same seed → identical traffic; new scenario → new seed. |
| How are costs computed? | Car: fuel by distance plus extra fuel for congestion delay, operating cost per km, parking by destination type, plus access and parking time. Bus 2.0 / metro 3.5 credits, 50 % transfer discount within 60 min. Every breakdown sums exactly to the total (tested). |
| How did you test? | 148 deterministic pytest tests (engines, consistency, MCP protocol, mocked-model loop mechanics), plus 13 real-model scenarios with saved traces; failed earlier runs are kept. A clean-environment install from the ZIP was verified. |
| What are the limitations? | Latency (2–25 s single requests, 45–60 s for multi-turn replanning on this GPU); the 4B model often drafts before calling tools (caught by the answer check); fictional, simplified city; pattern-based constraint detection. See `deliverables/testing/KNOWN_LIMITATIONS.md`. |
| Where is model reasoning? | Thinking is disabled (`think=false`); any reasoning markers are stripped; reasoning is never displayed, stored or logged. The trace shows only MCP calls and validation steps. |

## Rehearsal record

2026-12-09, demo steps 1–5 in Demo Mode (seed 452): 6.2 s, 24.8 s, 42 s (replanning), 7 s; total
≈ 115 s including the disruption click. Slide timing: to be rehearsed by the presenting group
members (≈ 2 minutes for 3 slides).
