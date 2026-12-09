# MOVA — Known limitations

Observed in testing of the final version (2026-12-09). Each item says what happens and how it is
mitigated. Nothing here is a hidden failure: every item was seen in real runs or is a design
boundary.

## Model behaviour (local Qwen3-4B-Instruct-2507, Q4_K_M)

- **Drafts before calling tools.** On follow-up questions the 4B model often writes an answer from
  the conversation history before calling `calculate_route_options`. The answer check rejects the
  draft (numbers not found in tool results) and asks once for a correction, which costs one extra
  model call. Recorded in the real-model reports as `answer_check rejected` followed by `ok`.
- **Wording.** The model sometimes phrases things loosely (e.g. calling walking "public
  transport"). Numbers, clock times, "only option", "unknown place", probability and
  fastest/cheapest/most-reliable claims (English) are checked against tool results; other
  wording is not. Turkish category wording is not checked.
- **Unverifiable answers.** If an answer still contains unverified values after the one
  correction, it is replaced by a deterministic summary built from the route result (shown as a
  verified engine result). Without a route result the answer is sent with a warning in the trace.
- **Constraint detection is pattern-based.** Budgets, deadlines, walking and transfer limits are
  recognised from common English and Turkish phrasings; unusual phrasings may only be picked up
  if the model passes them itself.

## Performance (AMD Radeon RX 6600M, Ollama Vulkan backend)

- Simple requests take about 2–5 s, single route requests about 15–25 s, multi-turn
  follow-up/replanning turns about 45–60 s. Prompt processing dominates; flash attention cannot be
  disabled in Ollama for this GPU (see `docs/test_results/benchmarks/`).
- The first request after start can be slower while the model loads (the dashboard warms it up).

## Simulation scope

- The city, traffic, fares, costs and delay risks are fictional and simplified; delay risk is an
  estimate, not a probability or guarantee.
- Buses do not divert around a closed road; the affected bus hop is removed.
- Disruptions are set from the dashboard only (not generated randomly).
- One shared world state per server: all browser tabs see the same clock and disruptions.

## Application

- Conversations are kept in server memory; restarting the dashboard clears them (the page
  restores a conversation only while the server keeps running). After a page reload the chat,
  route table and map route come back, but the MCP trace panel starts empty.
- One chat request is processed at a time; a second request gets "please wait".
- The dashboard is designed for desktop screens (it works at about 800 px width and up).

## Deliverables

- The report and `CONTRIBUTORS.md` list each member's assigned role and areas of responsibility
  as confirmed by the group; they are not derived from commit history.
- Presentation speakers are not assigned yet (`PRESENTATION_GUIDE.md`).
