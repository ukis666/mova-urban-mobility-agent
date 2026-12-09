# RESUME

- **Current phase / subtask:** Phase 2 complete (PASS). **Stopped — waiting for user approval to
  start Phase 3.** Approval policy: one phase per approval (brief §13.1).
- **Last verified checkpoint:** Phase 2 — `pytest -q` 50 passed; real-model acceptance 7/7 on the
  new city (`docs/test_results/phase2/`); dashboard checked in the browser.
- **Latest commit:** `git log --oneline -3` — "feat: add full city graph and interactive map"
  on top of `0063911` (LLM optimisation).
- **Working tree:** clean after the Phase 2 commit (verify with `git status`).
- **Model config:** `qwen3:4b-instruct`, think off, ctx 8192, temp 0.2 (D-012).
- **Blockers:** none.

## How to resume (PowerShell, project root)

```powershell
git status
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe -m pytest -q
.\run_mova.bat            # dashboard at http://127.0.0.1:8765
```

## Exact next action

After the user approves Phase 3 (brief §6 and §13.4): add a simulation clock and seeded traffic
model in `mova/domain/` (road baseline × day type × time-of-day profile × bounded seeded noise,
ASD Avenue +40–60 % on weekday mornings), a scenario object with ID, seed and revision kept by the
MCP server (persisted so a browser refresh does not change it), MCP tools/resources for the clock
and Generate New Scenario, dashboard clock controls, and reproducibility tests. Edit the city
spec only in `scripts/build_city.py` and re-run it.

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
