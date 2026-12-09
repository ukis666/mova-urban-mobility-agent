# Local LLM performance optimisation — measured results (2026-12-09)

All numbers are real measurements on this machine. Raw data: the JSON/MD files in this folder.

## Hardware and runtime

- GPU: AMD Radeon RX 6600M, 8 GB (discrete). The integrated Radeon GPU is ignored by Ollama.
- Ollama 0.40.13 on Windows 11. Active backend: **Vulkan** (`ggml-vulkan`, all 37/37 layers on
  the GPU). Ollama's bundled ROCm v7.1 backend does not support this GPU (gfx1032) on Windows:
  with Vulkan disabled, Ollama falls back to the CPU.
- Ollama always starts llama.cpp with `--flash-attn auto|on` (there is no "off" setting).

## Backend micro-benchmark (`scripts/benchmark_backend.py`, qwen3:4b-instruct, ctx 8192)

| Configuration | Cold load (s) | Prompt tok/s (~150 tok) | Prompt tok/s (~3 000 tok) | Generation tok/s |
|---|---|---|---|---|
| Ollama, Vulkan (default, flash attention auto) | 5.1 | ~450 | ~160 | 50–62 |
| Ollama, Vulkan, `OLLAMA_FLASH_ATTENTION=1` | 4.8 | ~450 | ~159 | 50–62 |
| Ollama, Vulkan disabled → CPU (ROCm unsupported) | 2.8 | n/a | 76 | 8.9 |
| llama.cpp `llama-server` (bundled with Ollama), Vulkan, flash attention auto, ub 1024 | – | ~413 | ~159 | 50–60 |
| same, flash attention **off**, ub 512 | – | 270–480 | **~630** | 36–58 |
| same, flash attention on, ub 256 | – | ~413 | ~159 | 48–60 |

Finding: on this RDNA2 GPU with the Vulkan backend, flash attention makes prompt processing
scale super-linearly with prompt length. Disabling it is ~4x faster for 3 000-token prompts but
slower for generation. Ollama cannot disable it, so we keep Ollama (stable, already on the GPU)
and **reduce prompt length** instead (D-012). Running `llama-server` directly with flash
attention off remains a documented alternative, not adopted.

## Model comparison on the 7 Phase 1 acceptance scenarios (real model, real MCP)

| Run | Model | Think | ctx | temp | Result | Total (s) | Multi-tool S1 (s) | Simple S5 (s) |
|---|---|---|---|---|---|---|---|---|
| Phase 1 baseline (`../phase1/acceptance_20261209_144214`) | qwen3:4b (Thinking-2507) | hidden | 16384 | 0.6 | 7/7 | 346.5 | 97.8 | 12.2 |
| `instruct_ctx8k_t02` | qwen3:4b-instruct (Instruct-2507) | off | 8192 | 0.2 | 6/7 | 66.4 | 30.5 | 2.6 |
| `instruct_ctx8k_t02_compact` (compact observations) | qwen3:4b-instruct | off | 8192 | 0.2 | 4/7* | 41.3 | 17.1 | 2.3 |
| `instruct_ctx4k_t02_compact` | qwen3:4b-instruct | off | 4096 | 0.2 | 4/7* | 41.3 | 17.0 | 2.3 |
| **`instruct_ctx8k_t02_final`** (selected) | qwen3:4b-instruct | off | 8192 | 0.2 | **7/7** | **45.4** | **15.5** | **2.4** |

\* Failures exposed real grounding problems of the smaller model (invented constraints,
skipping `resolve_location` for an unknown place, misreported fastest option) and one overly
strict checker (an imperative "Please clarify which one you mean" was rejected for lacking "?").
Fixes: model-facing "highlights" in route results, stricter prompt/tool wording, simplified
optional-parameter schemas, and the argument-grounding guard (D-013).

Per-call observations (selected config): generation ~50–58 tok/s; warm model load 0.01 s;
cold load ~4–5 s (avoided by the startup warm-up and `keep_alive=30m`); 1–5 LLM calls per
request; the longest single call is the one that reads the route result.

ctx 4096 and 8192 gave identical latency (cost depends on actual tokens, not the window).
8192 is kept for headroom with the larger Phase 2 city.

## Targets

| Target | Measured (selected config) | Status |
|---|---|---|
| Simple request < 5 s (warm) | 2.0–3.8 s (S2–S6) | met |
| Multi-tool request < 15 s (≤ 30 s upper) | 15.2–15.5 s (S1, S7) | upper target met; preferred target borderline |
| No model reload between requests | load 0.01 s on every warm call | met |
