# Project State

_Last updated: 2026-12-09 (Phase 0 complete; Phase 1 in progress)_

## Environment (verified 2026-12-09)

| Item | Finding | Status |
|---|---|---|
| Project root | `NLP_PROJECT` on the user's Desktop (path contains `ş`) | PASS |
| OS | Windows 11 Pro 10.0.26300 | PASS |
| CPU | AMD Ryzen 7 5800H, 8 cores / 16 threads | PASS |
| RAM | 15.4 GB total (~3.6 GB free at inspection time) | PASS (tight) |
| GPU | AMD Radeon RX 6600M 8 GiB (discrete) + Radeon iGPU; Ollama uses Vulkan on the RX 6600M; ROCm path disabled ("AMD driver is too old") | PASS (Vulkan) |
| Disk | ~215 GB free on C: | PASS |
| Python | 3.11.9 (`py -3.11`); uv also installed | PASS |
| Git | 2.55.0, user.name/email configured | PASS |
| GitHub CLI | 2.97.0, logged in as `ukis666` (keyring, scopes incl. `repo`) | PASS |
| Remote | `origin` → `https://github.com/ukis666/mova-urban-mobility-agent.git` (public, was empty) | PASS |
| Ollama | 0.40.13, server on `127.0.0.1:11434` (started by tray app 13:58 today; not always running — see D-005) | PASS |
| Model | `qwen3:4b` present (= Qwen3-4B-Thinking-2507, Q4_K_M), 100% GPU, capabilities: completion/tools/thinking | PASS |
| Thinking control | `think:false` not honoured by this model → `hidden` mode (D-004) | PASS (with documented deviation) |

## Components

| Component | Status |
|---|---|
| Repo skeleton, agent instructions, state files | PASS (Phase 0) |
| Sample city + deterministic routing | NOT RUN (Phase 1, in progress) |
| MCP server (≥3 tools) | NOT RUN |
| MCP client + runtime discovery | NOT RUN |
| Ollama adapter + thinking suppression | NOT RUN |
| Agent loop | NOT RUN |
| Dashboard (map + chat + trace) | NOT RUN |
| Real-model acceptance tests | NOT RUN |
