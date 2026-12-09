# RESUME

- **Current phase / subtask:** Phase 6 complete (PASS) — all phases done. No further phase is
  defined; wait for user instructions.
- **Last verified checkpoint:** `pytest -q` 148 passed; final real-model regression 13/13
  (`docs/test_results/phase6/`); clean-environment test from the ZIP; demo rehearsal in the browser.
- **Latest commit:** `git log --oneline -3` — "docs: add final deliverables" (Phase 6).
- **Working tree:** clean after the Phase 6 commit (the user's own untracked videos/downloads in
  the project root are not part of the project and must not be committed or deleted).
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

None pending. Team information is in `CONTRIBUTORS.md`, report §8 and the slide footer.
Open items for the group: assign speakers in `PRESENTATION_GUIDE.md` and rehearse the slides.
To change the report: edit `deliverables/report/MOVA_Report.tex`, rebuild with pdflatex + bibtex.
To change the slides: `scripts/build_presentation.py` with python-pptx, export PDF from PowerPoint. After any code change: commit, then `scripts/package_source.py` to rebuild the ZIP.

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
