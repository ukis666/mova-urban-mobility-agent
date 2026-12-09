# RESUME

- **Current phase / subtask:** LLM performance optimisation DONE (PASS) → **Phase 2 in progress**
  (approved by the user on 2026-12-09; stop after Phase 2 and wait for approval of Phase 3).
- **Last verified checkpoint:** optimisation — `qwen3:4b-instruct`, Ollama Vulkan, ctx 8192,
  temp 0.2; acceptance 7/7 PASS in 45 s
  (`docs/test_results/benchmarks/acceptance_20261209_155532_instruct_ctx8k_t02_final.md`);
  `pytest -q` 39 passed. Summary: `docs/test_results/benchmarks/BENCHMARK_SUMMARY.md`.
- **Latest commit:** `git log --oneline -3` — "perf: switch to qwen3:4b-instruct and compact model
  observations".
- **Working tree:** verify with `git status`.
- **Blockers:** none.

## How to resume (PowerShell, project root)

```powershell
git status
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe -m pytest -q
.\run_mova.bat            # dashboard at http://127.0.0.1:8765
```

## Exact next action

Phase 2 (approved): replace `mova/data/sample_city.json` with a stable irregular
city (~100–150 nodes, ~20 POIs, named roads/districts), extend `mova/domain/city.py` validation
(connectivity, reachability of all POIs), keep `routing.py` deterministic (Dijkstra/A*), extend
the SVG map (zoom/pan already present), and add graph tests. Keep the MCP tool contract stable
(location IDs, route IDs, error codes) so Phase 1 tests keep passing.

## Optional: attribution correction (only with explicit user approval)

Phase 0 commit `74eef1c` on the public `origin/main` has a `Co-Authored-By` trailer. Removing it
rewrites published history (all later commit IDs change) and needs a force-push, so it is **not**
done by default. Leaving it is also acceptable: it is an accurate record. If the user approves:

```powershell
git status                                   # must be clean; commit or stash work first
git branch backup/pre-attribution-fix        # safety copy of the current history
git filter-branch --msg-filter "sed -e '/^Co-Authored-By:/d'" -- main
git log --format=%B main | Select-String "Co-Authored-By"         # expect no output
git diff backup/pre-attribution-fix main --stat                    # expect no output (same files)
git push --force-with-lease=main:<old-main-sha> origin main        # the step that needs approval
```

Notes: the old commits stay reachable on GitHub by SHA for some time and in any existing clones;
keep `backup/pre-attribution-fix` until the result is confirmed; collaborators must re-clone or
reset to the new `origin/main`.
