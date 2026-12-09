# Blockers

## Open

_None._ Phase 2 needs user approval only.

## Decisions awaiting the user

- **U-1 Model variant (optional).** Installed `qwen3:4b` is the thinking-only 2507 build; reasoning
  is hidden but costs latency (multi-tool turns ~80–100 s). Option: approve pulling
  `qwen3:4b-instruct-2507-q4_K_M` (~2.5 GB, same Qwen3-4B family, non-thinking) and set
  `MOVA_THINK_MODE=off`. Not done without approval (D-004).

## Risks / watch items

- **R-1 Ollama server not always running.** Started on demand by the tray app. Mitigated by health
  checks with actionable errors (D-005).
- **R-2 Latency of the thinking model** (see U-1). The demo must allow ~1.5 min for route requests.
- **R-3 RAM headroom.** 15.4 GB total; model runs in VRAM (5.1 GB at 16K context).
- **R-4 Occasional empty model turns.** The thinking model sometimes returns no content and no tool
  call; the loop nudges once (observed in P1-S6). Watch in Phase 5.

## Resolved

- Ollama connection warning during setup: diagnosed (server not running at that moment), D-005.
- `think:false` leaking reasoning: resolved via `hidden` mode + sanitiser, D-004.
