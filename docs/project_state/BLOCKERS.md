# Blockers

## Open

_None._ Phase 4 needs user approval only.

## Decisions awaiting the user

_None._

## Risks / watch items

- **R-1 Ollama server not always running.** Started on demand by the tray app. Mitigated by health
  checks with actionable errors (D-005).
- **R-2 Latency.** Multi-tool requests ~15 s with `qwen3:4b-instruct` (preferred target 15 s,
  upper 30 s). Prompt length dominates (flash attention cannot be disabled in Ollama on this GPU);
  keep tool observations compact as features grow (D-012).
- **R-3 RAM headroom.** 15.4 GB total; the model runs in VRAM (3.9 GB at 8K context).
- **R-4 Small-model grounding.** The instruct model sometimes invents optional constraints
  (guarded, D-013) and may misquote options; Phase 5 adds structured answer validation (brief §13.6).

- **R-5 Clock vs. conversation.** Earlier answers in a conversation reflect older revisions;
  mitigated by the revision-change system note and the stale-route notice (D-017). The model may
  still occasionally paraphrase traffic terms loosely (e.g. "baseline").

## Resolved

- Ollama connection warning during setup: diagnosed (server not running at that moment), D-005.
- `think:false` leaking reasoning with the Thinking model: `hidden` mode + sanitiser, D-004.
- U-1 model variant: resolved by user instruction — `qwen3:4b-instruct` pulled and adopted (D-012).
- Thinking-model latency (~80–100 s per multi-tool turn): resolved, D-012.
