# RESUME

- **Current phase / subtask:** Phase 5 complete (PASS). **Stopped — waiting for user approval to
  start Phase 6.** Approval policy: one phase per approval (brief §13.1).
- **Last verified checkpoint:** Phase 5 — `pytest -q` 147 passed; real-model regression
  13/13 (225.7 s) in Test Mode (`docs/test_results/phase5/`); dashboard checked in the browser.
- **Latest commit:** `git log --oneline -3` — "feat: add disruptions, route re-validation and
  conversation memory" on top of `b93a520` (Phase 4).
- **Working tree:** clean after the Phase 5 commit (verify with `git status`).
- **Model config:** `qwen3:4b-instruct`, think off, ctx 8192, temp 0.2 (D-012).
- **Simulation:** `MOVA_SIM_MODE` = random (default) | demo | test; `MOVA_SIM_RESUME=1` (D-017).
- **Blockers:** none.

## How to resume (PowerShell, project root)

```powershell
git status
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe -m pytest -q
.\run_mova.bat            # dashboard at http://127.0.0.1:8765
```

Restart the dashboard after backend or data changes (the MCP subprocess caches the city).
Economics coefficients live only in `scripts/build_city.py`; re-run it after editing.

## Exact next action

After the user approves Phase 6: clean-environment setup test from the README (fresh venv),
final test report across all phases, ≤5-page report and ≤3-slide presentation, demo script
(five academic categories, including the P5-S2 disruption demo from the dashboard), source ZIP
check (no secrets, weights, caches, runtime state).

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
