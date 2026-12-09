# Project State

_Last updated: 2026-12-09 — Phase 0 PASS, Phase 1 PASS. Waiting for user approval before Phase 2._

## Environment (verified 2026-12-09)

| Item | Finding | Status |
|---|---|---|
| Project root | `NLP_PROJECT` on the user's Desktop (path contains `ş`) | PASS |
| OS | Windows 11 Pro 10.0.26300 | PASS |
| CPU | AMD Ryzen 7 5800H, 8 cores / 16 threads | PASS |
| RAM | 15.4 GB total (~3.6 GB free at inspection time) | PASS (tight) |
| GPU | AMD Radeon RX 6600M 8 GiB + Radeon iGPU; Ollama uses Vulkan on the RX 6600M (ROCm disabled: "AMD driver is too old") | PASS (Vulkan) |
| Disk | ~215 GB free on C: | PASS |
| Python | 3.11.9 (`py -3.11`); uv also installed | PASS |
| Git / GitHub CLI | Git 2.55.0; gh 2.97.0 logged in as `ukis666` (keyring) | PASS |
| Remote | `origin` → `https://github.com/ukis666/mova-urban-mobility-agent.git` (public; visibility unchanged) | PASS |
| Ollama | 0.40.13 on `127.0.0.1:11434`; started on demand by the tray app (D-005) | PASS |
| Model | `qwen3:4b` = Qwen3-4B-Thinking-2507 Q4_K_M; 100% GPU at num_ctx 16384 (5.1 GB loaded) | PASS |
| Thinking control | `think:false` not honoured by this model → `hidden` mode (D-004) | PASS (documented deviation) |

## Components

| Component | Location | Status |
|---|---|---|
| Repo skeleton, agent instructions, state files | root, `docs/` | PASS |
| Sample city (12 places, 14 roads, B1/B2 bus, M1 metro) + validation | `mova/data/sample_city.json`, `mova/domain/city.py` | PASS (unit tests) |
| Deterministic multimodal routing, constraints, comparison | `mova/domain/routing.py` | PASS (unit tests) |
| Location resolver (EN/TR, ambiguity, not-found suggestions) | `mova/domain/locations.py` | PASS (unit tests) |
| MCP server, 5 tools + 2 resources, structured errors | `mova/mcp_server/server.py` | PASS (protocol tests) |
| MCP client, stdio, runtime discovery | `mova/mcp_client/client.py` | PASS (protocol tests) |
| Ollama adapter, thinking dropped + sanitiser | `mova/llm/` | PASS (unit + real model) |
| Bounded agent loop, trace, guards | `mova/agent/` | PASS (mocked mechanics + real model) |
| Dashboard: map, route table, chat, MCP trace, health | `mova/web/` | PASS (browser check, real model) |
| Launch/setup scripts | `run_mova.bat`, `scripts/` | PASS (setup script run; `run_mova.bat` run on port 8766: env check OK, server up, `/api/health` ready) |
| Attribution policy | `.claude/settings.json`, `AGENTS.md` §7 | Applied (D-011) |

## Latest test evidence

- `pytest -q`: **37 passed** (domain, sanitiser, real MCP protocol, mocked agent mechanics).
- Real-model acceptance `docs/test_results/phase1/acceptance_20261209_144214.{json,md}`:
  **7/7 PASS** (seed 452). An earlier identical run also passed 7/7 but saved nothing because of
  a false-positive guard (D-010).
- Dashboard: real query in the browser → 3 MCP tool calls, route table + map highlight + trace
  rendered, 90 s.

## Phase 1 acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Qwen3-4B running locally | PASS | Ollama 0.40.13, 100% GPU |
| 2 | Student-developed MCP server | PASS | `mova/mcp_server/server.py` |
| 3 | Real MCP client over MCP protocol | PASS | stdio JSON-RPC, protocol 2025-11-25 |
| 4 | Runtime tool discovery | PASS | `tools/list` at every turn (trace step 0) |
| 5 | ≥3 distinct functional tools | PASS | 5 tools |
| 6 | Natural-language input | PASS | chat UI + acceptance prompts |
| 7 | Dynamic tool selection | PASS | different tool sets per scenario (0–3 calls); S6 took different valid paths across runs |
| 8 | Structured results returned to LLM | PASS | JSON tool messages; mocked test asserts it |
| 9 | Evaluation of intermediate results | PASS | S3 ambiguity → clarification; S4 not_found → no route; S6 invalid_constraint → explanation |
| 10 | Meaningful final response | PASS | grounded numbers checked in S1/S7 |
| 11 | Visible, separate MCP trace | PASS | dashboard trace panel |
| 12 | Thinking output hidden | PASS | `thinking` dropped; 0 leaks; no reasoning in saved results |

## Known limitations (Phase 1)

- Latency: 8–106 s per message (hidden reasoning tokens). Multi-tool route requests take ~80–100 s.
- Tiny fixed city and a static traffic snapshot; no clock, seeds or scenarios yet.
- Final answers are terse; comparison explanations will be improved in Phase 5.
- Conversation memory keeps user/assistant text only; follow-up questions were not part of the Phase 1 tests.
