# Blockers

## Open

_None blocking Phase 1._

## Risks / watch items

- **R-1 Ollama server not always running.** Started on demand by the tray app. Mitigation:
  health checks with actionable errors (D-005).
- **R-2 Thinking-only model latency.** `qwen3:4b` always reasons (hidden), adding seconds per LLM
  call. Option awaiting user decision: approve `qwen3:4b-instruct-2507-q4_K_M` (D-004).
- **R-3 RAM headroom.** 15.4 GB total, ~3.6 GB free during inspection while other apps were open.
  The model runs on the GPU (VRAM), so system RAM pressure is moderate.

## Resolved

_None yet._
