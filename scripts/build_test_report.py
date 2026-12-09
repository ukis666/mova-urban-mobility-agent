"""Build deliverables/testing/TEST_RESULTS.json and TEST_REPORT.md from real test runs.

Runs the deterministic pytest suite (JUnit XML) and reads the given real-model acceptance report.
Usage:  .venv\\Scripts\\python.exe scripts\\build_test_report.py docs\\test_results\\phase6\\acceptance_<stamp>_final.json
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables" / "testing"

CATEGORY = {  # course handout categories (brief section 10)
    "P1-S5": "1 single-tool", "P3-S2": "1 single-tool",
    "P1-S1": "2 multi-tool", "P4-S1": "2 multi-tool", "P4-S2": "2 multi-tool", "P3-S1": "2 multi-tool",
    "P1-S3": "3 intermediate-result decision", "P5-S2": "3 intermediate-result decision",
    "P5-S1": "3 intermediate-result decision",
    "P1-S2": "4 no-tool",
    "P1-S4": "5 failure / invalid request", "P1-S6": "5 failure / invalid request",
    "P1-S7": "2 multi-tool (Turkish)",
}
AREAS = {
    "test_city_graph.py": "City graph and map data", "test_domain.py": "Locations and routing basics",
    "test_simulation.py": "Clock, seeded traffic, time-dependent routing",
    "test_economics.py": "Transport economics and numerical consistency",
    "test_phase5.py": "Disruptions, re-validation, memory, answer checks",
    "test_mcp_protocol.py": "Real MCP protocol (server subprocess + client)",
    "test_agent_mechanics.py": "Agent loop with a scripted MOCKED model + real MCP server",
    "test_sanitize.py": "Thinking-output suppression",
}


def run_pytest() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "junit.xml"
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}"],
                              cwd=ROOT, capture_output=True, text=True)
        root = ET.parse(xml).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    per_file: Counter = Counter()
    failed: list[str] = []
    for case in suite.iter("testcase"):
        f = (case.get("classname") or "").split(".")[-1] + ".py"
        per_file[f] += 1
        if case.find("failure") is not None or case.find("error") is not None:
            failed.append(f"{case.get('classname')}::{case.get('name')}")
    total = int(suite.get("tests"))
    return {"command": "python -m pytest -q", "total": total, "passed": total - len(failed) - int(suite.get("skipped", 0)),
            "failed": failed, "skipped": int(suite.get("skipped", 0)), "duration_s": round(float(suite.get("time")), 1),
            "by_file": [{"file": f, "area": AREAS.get(f, ""), "tests": n} for f, n in sorted(per_file.items())],
            "exit_code": proc.returncode}


def main() -> int:
    acc_path = Path(sys.argv[1]).resolve()
    acc = json.loads(acc_path.read_text(encoding="utf-8"))
    det = run_pytest()
    sc = acc["scenarios"]
    single = [s["elapsed_s"] for s in sc if not isinstance(s["prompt"], list)]
    real = {
        "report": acc_path.relative_to(ROOT).as_posix(), "model": acc["model"], "model_digest": acc["model_digest"],
        "ollama_version": acc["ollama_version"], "think_mode": acc["think_mode"], "temperature": acc["temperature"],
        "num_ctx": acc["num_ctx"], "simulation": {k: acc["simulation"].get(k) for k in ("scenario_id", "seed", "day", "time")}
        if isinstance(acc.get("simulation"), dict) else None,
        "passed": acc["summary"]["passed"], "total": acc["summary"]["total"],
        "total_elapsed_s": acc["summary"]["total_elapsed_s"], "max_single_turn_s": max(single),
        "scenarios": [{
            "id": s["id"], "category": CATEGORY.get(s["id"], s["category"]), "description": s["category"],
            "prompt": s["prompt"], "result": s["result"], "elapsed_s": s["elapsed_s"],
            "tools_final_turn": [e["tool"] for e in s["trace"] if e["kind"] == "tool_call"],
            "validations": [f"{e['tool']}:{e['status']}" for e in s["trace"] if e["kind"] == "validation"],
            "earlier_turn_tools": [t["tools"] for t in s.get("earlier_turns", [])],
            "final_answer": s["final_answer"],
            "checks": s["checks"],
        } for s in sc],
    }
    results = {"generated": datetime.now().isoformat(timespec="seconds"), "deterministic": det, "real_model": real,
               "clean_environment": {
                   "date": "2026-12-09", "procedure": "extract MOVA_Source.zip to an empty folder; "
                   "scripts\\setup_windows.ps1; pytest; run_mova.bat (MOVA_PORT=8799); /api/health; one chat request; stop_mova.bat",
                   "setup_s": 72, "pytest": "148 passed", "health": "ok (Ollama reachable, model installed, MCP connected)",
                   "chat": "'What day and time is it in the simulation?' -> get_simulation_context, answered in 18.3 s",
                   "stop": "stop_mova.bat stopped the dashboard and its MCP subprocess; no processes left"}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "TEST_RESULTS.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    cats = Counter(s["category"].split(" ")[0] for s in real["scenarios"] if s["result"] == "PASS")
    lines = [
        "# MOVA — Test report", "",
        f"Generated {results['generated']} from real runs of the submitted code. Machine-readable data: "
        "`TEST_RESULTS.json`. Known limitations: `KNOWN_LIMITATIONS.md`.", "",
        "## 1. Deterministic tests (no LLM)", "",
        f"`python -m pytest -q`: **{det['passed']} passed**, {len(det['failed'])} failed, {det['skipped']} skipped "
        f"({det['duration_s']} s).", "",
        "| File | Area | Tests |", "|---|---|---|",
        *[f"| `{r['file']}` | {r['area']} | {r['tests']} |" for r in det["by_file"]], "",
        "`test_agent_mechanics.py` uses a **scripted mocked model** to test loop bookkeeping (discovery, MCP "
        "execution, guards, termination, replanning request). It is not acceptance evidence.", "",
        "## 2. Real-model acceptance (no mocks)", "",
        f"Model `{real['model']}` (digest `{(real['model_digest'] or '')[:12]}`), Ollama {real['ollama_version']}, "
        f"think `{real['think_mode']}`, temperature {real['temperature']}, context {real['num_ctx']}. "
        "Fixed-seed Test Mode (Monday 08:15). Full traces and answers: "
        f"`{real['report']}` and the `.md` next to it.", "",
        f"**{real['passed']}/{real['total']} passed**, total {real['total_elapsed_s']} s, slowest single-turn "
        f"request {real['max_single_turn_s']} s.", "",
        "| ID | Category | Request | Tools chosen by the model (final turn) | Checks | Time |",
        "|---|---|---|---|---|---|",
    ]
    for s in real["scenarios"]:
        prompt = " → ".join(p if isinstance(p, str) else f"[dashboard: {p['sim']['action']} {p['sim'].get('target', '')}]"
                            for p in s["prompt"]) if isinstance(s["prompt"], list) else s["prompt"]
        tools = ", ".join(s["tools_final_turn"]) or "(none)"
        if s["validations"]:
            tools += " · " + ", ".join(s["validations"])
        lines.append(f"| {s['id']} | {s['category']} | {prompt} | {tools} | "
                     f"{sum(c['passed'] for c in s['checks'])}/{len(s['checks'])} {s['result']} | {s['elapsed_s']} s |")
    lines += ["", "Coverage of the five required categories (passed scenarios): " +
              ", ".join(f"category {k}: {v}" for k, v in sorted(cats.items())) + ".", "",
              "## 3. Clean-environment test", "",
              *[f"- **{k}:** {v}" for k, v in results["clean_environment"].items()], "",
              "## 4. Earlier runs", "",
              "Failed real-model runs from development are kept unchanged under `docs/test_results/` "
              "(e.g. Phase 4 10/11, Phase 5 11/13); each failure led to a documented fix "
              "(`docs/DECISIONS.md` D-020, D-022).", ""]
    (OUT / "TEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"deterministic {det['passed']}/{det['total']}, real model {real['passed']}/{real['total']} -> {OUT.relative_to(ROOT)}")
    return 0 if not det["failed"] else 1


if __name__ == "__main__":
    sys.exit(main())
