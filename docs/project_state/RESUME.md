# RESUME

- **Current phase / subtask:** Phase 3 complete (PASS). **Stopped — waiting for user approval to
  start Phase 4.** Approval policy: one phase per approval (brief §13.1).
- **Last verified checkpoint:** Phase 3 — `pytest -q` 90 passed; real-model regression 9/9 in
  Test Mode (`docs/test_results/phase3/`); dashboard clock controls checked in the browser.
- **Latest commit:** `git log --oneline -3` — "feat: add simulation clock and seeded
  time-dependent traffic" on top of `2e1d0d6` (Phase 2).
- **Working tree:** clean after the Phase 3 commit (verify with `git status`).
- **Model config:** `qwen3:4b-instruct`, think off, ctx 8192, temp 0.2 (D-012).
- **Simulation:** `MOVA_SIM_MODE` = random (default) | demo | test; `MOVA_SIM_RESUME=1` resumes
  `runtime/simulation_state.json` (D-017).
- **Blockers:** none.

## How to resume (PowerShell, project root)

```powershell
git status
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe -m pytest -q
.\run_mova.bat            # dashboard at http://127.0.0.1:8765
```

Restart the dashboard after backend or data changes (the MCP subprocess caches the city).

## Exact next action

After the user approves Phase 4 (brief §13.5): rework car costs in `mova/domain/routing.py`
(distance-based fuel/energy, destination parking by zone/duration, any agreed extra costs) and
transit fare rules (transfers, line fares), keep per-leg `cost_breakdown` summing exactly to
`fare_credits`, expose the economics in tool results and the dashboard, extend
`tests/test_domain.py` with economics tests, and keep the model-facing compaction in
`mova/agent/agent.py` in sync. Edit the city spec only in `scripts/build_city.py` and re-run it.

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
