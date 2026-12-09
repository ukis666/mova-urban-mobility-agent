# RESUME

- **Current phase / subtask:** Phase 1 complete (PASS). **Stopped — waiting for user approval to
  start Phase 2.**
- **Last verified checkpoint:** Phase 1 acceptance 7/7 PASS with real qwen3:4b
  (`docs/test_results/phase1/acceptance_20261209_144214.md`); `pytest -q` 37 passed.
- **Latest commit:** `git log --oneline -3` — Phase 1 commit "feat: add local LLM and MCP vertical
  slice" on top of Phase 0 `74eef1c`.
- **Working tree:** clean after the Phase 1 commit (verify with `git status`).
- **Last test results:** see PROJECT_STATE.md "Latest test evidence".
- **Blockers:** none. Optional user decision U-1 (instruct model variant) in BLOCKERS.md.

## How to resume (PowerShell, project root)

```powershell
git status
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe -m pytest -q
.\run_mova.bat            # dashboard at http://127.0.0.1:8765
```

## Exact next action

After the user approves Phase 2: replace `mova/data/sample_city.json` with a stable irregular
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
