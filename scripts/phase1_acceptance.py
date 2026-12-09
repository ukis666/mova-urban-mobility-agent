"""Phase 1 real-model acceptance run (qwen3:4b via Ollama + real MCP server/client).

NO MOCKS: every scenario goes through the real local model and the real MCP protocol.
Results (tool calls, arguments, concise observations, final answers, timings, checks) are
saved to docs/test_results/phase1/. The model's reasoning ("thinking") is never saved; the
runner asserts that no reasoning markers appear in what it writes.

Usage:  .venv\\Scripts\\python.exe scripts\\phase1_acceptance.py [--only P1-S1,P1-S2] [--seed 452]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mova.agent import MovaAgent  # noqa: E402
from mova.config import Settings  # noqa: E402
from mova.llm.ollama_client import OllamaChatClient  # noqa: E402
from mova.mcp_client import McpToolClient  # noqa: E402

OUT_DIR = ROOT / "docs" / "test_results" / "phase1"
REASONING_MARKERS = re.compile(r"</?think>", re.IGNORECASE)


def has_key(obj, key: str) -> bool:
    if isinstance(obj, dict):
        return key in obj or any(has_key(v, key) for v in obj.values())
    if isinstance(obj, list):
        return any(has_key(v, key) for v in obj)
    return False


def tools_called(r) -> list[str]:
    return [e["tool"] for e in r.trace if e["kind"] == "tool_call" and e["status"] != "rejected"]


def results_of(r, tool: str) -> list[dict]:
    return [e["result"] for e in r.trace if e["kind"] == "tool_call" and e["tool"] == tool and isinstance(e["result"], dict)]


def numbers_in(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", text.replace(",", ".")))


# ---- scenario checks: each returns a list of (check_name, passed, detail) -------------------

def check_s1(r):
    called = tools_called(r)
    routes = results_of(r, "calculate_route_options")
    ok_routes = [x for x in routes if x.get("ok")]
    checks = [
        ("multiple distinct MCP tools called", len(set(called)) >= 2, f"tools={called}"),
        ("calculate_route_options succeeded", bool(ok_routes), f"{len(ok_routes)} successful route calls"),
    ]
    if ok_routes:
        res = ok_routes[-1]
        opts = {o["route_id"]: o for o in res["options"]}
        f = opts[res["summary"]["fastest_route_id"]]
        c = opts[res["summary"]["cheapest_route_id"]]
        nums = numbers_in(r.reply)
        f_ok = str(f["total_time_min"]) in nums or str(f["fare_credits"]) in nums
        c_ok = str(c["total_time_min"]) in nums or (c["fare_credits"] == 0 and re.search(r"\b0\b|free|no cost|ücretsiz", r.reply, re.I))
        checks.append(("answer reports fastest option numbers from tool output", bool(f_ok), f"fastest={f['label']} {f['total_time_min']} min / {f['fare_credits']} cr"))
        checks.append(("answer reports cheapest option numbers from tool output", bool(c_ok), f"cheapest={c['label']} {c['total_time_min']} min / {c['fare_credits']} cr"))
        ids_from_resolve = {x["location"]["location_id"] for x in results_of(r, "resolve_location") if x.get("status") == "resolved"}
        args = [e["arguments"] for e in r.trace if e["tool"] == "calculate_route_options"][-1]
        checks.append(("route arguments grounded in earlier observations",
                       {args.get("origin_id"), args.get("destination_id")} <= (ids_from_resolve | {"loc_home"}) and bool(ids_from_resolve),
                       f"args={args}, resolved_ids={sorted(ids_from_resolve)}"))
    return checks


def check_s2(r):
    return [("no tool call", r.tool_calls == 0, f"tools={tools_called(r)}"),
            ("non-empty answer mentioning transfer", bool(re.search(r"transfer|change", r.reply, re.I)), r.reply[:80])]


def check_s3(r):
    res = results_of(r, "resolve_location")
    amb = any(x.get("status") == "ambiguous" for x in res)
    routed = any(x.get("ok") for x in results_of(r, "calculate_route_options"))
    asks = "?" in r.reply and re.search(r"station", r.reply, re.I)
    return [("ambiguity detected via resolve_location", amb, f"statuses={[x.get('status') for x in res]}"),
            ("asks the user which station", bool(asks), r.reply[:120]),
            ("no route presented as final", not routed or bool(asks), f"route calls ok={routed}")]


def check_s4(r):
    res = results_of(r, "resolve_location")
    nf = any(x.get("status") == "not_found" for x in res)
    routed = any(x.get("ok") for x in results_of(r, "calculate_route_options"))
    says_unknown = re.search(r"not (?:exist|found|in|part|recogni|know|available|locate)|doesn.t exist|unknown|no (?:place|location)|couldn.t find|could not find|isn.t|is not", r.reply, re.I)
    return [("unknown place detected via resolve_location", nf, f"statuses={[x.get('status') for x in res]}"),
            ("no route fabricated", not routed, f"route calls ok={routed}"),
            ("answer says the place is unknown", bool(says_unknown), r.reply[:120])]


def check_s5(r):
    ctx = results_of(r, "get_simulation_context")
    return [("get_simulation_context called", bool(ctx), f"tools={tools_called(r)}"),
            ("answer matches day and time", "Monday" in r.reply and "08:15" in r.reply, r.reply[:100])]


def check_s6(r):
    routes = results_of(r, "calculate_route_options")
    rejected_by_tool = any(x.get("ok") is False and x.get("error", {}).get("code") == "invalid_constraint" for x in routes)
    valid_claim = any(x.get("ok") and "max_fare_credits" in json.dumps(x) for x in routes)
    mentions = re.search(r"negative|invalid|cannot|can't|not valid|positive", r.reply, re.I)
    return [("negative budget rejected (by tool or by agent)", rejected_by_tool or (not valid_claim and bool(mentions)), f"tool_rejected={rejected_by_tool}"),
            ("answer explains the budget is invalid", bool(mentions), r.reply[:120])]


def check_s7(r):
    turkish = re.search(r"[çğıöşüÇĞİÖŞÜ]|\b(rota|dakika|kredi|en ucuz|yürü)", r.reply, re.I)
    return [("route tool called", "calculate_route_options" in tools_called(r), f"tools={tools_called(r)}"),
            ("answer in Turkish", bool(turkish), r.reply[:100])]


SCENARIOS = [
    ("P1-S1", "multi-tool + intermediate-result evaluation",
     "Find a route from my home to the university. Compare the cheapest and fastest options.", check_s1),
    ("P1-S2", "no-tool", "Explain what a public-transport transfer means.", check_s2),
    ("P1-S3", "ambiguous request", "Plan a trip from home to the station.", check_s3),
    ("P1-S4", "invalid request (unknown place)", "How do I get from home to the Moon Base?", check_s4),
    ("P1-S5", "single-tool", "What day and time is it in the simulation?", check_s5),
    ("P1-S6", "invalid constraint", "Find a route from home to the hospital with a budget of -5 credits.", check_s6),
    ("P1-S7", "Turkish request", "Evden üniversiteye en ucuz rota hangisi?", check_s7),
]


async def run(only: set[str] | None, seed: int | None) -> int:
    import os
    if seed is not None:
        os.environ["MOVA_LLM_SEED"] = str(seed)
    settings = Settings()
    llm = OllamaChatClient(settings)
    health = await llm.health()
    if not health.get("reachable") or not health.get("model_installed"):
        print("Ollama/model not ready:", health.get("error"))
        return 2
    show = (await llm._client.post("/api/show", json={"model": settings.model})).json()
    tags = (await llm._client.get("/api/tags")).json()["models"]
    digest = next((m["digest"] for m in tags if m["name"] == settings.model), None)
    started = datetime.now()
    report = {
        "suite": "phase1_acceptance", "mocked_model": False,
        "started": started.isoformat(timespec="seconds"),
        "model": settings.model, "model_digest": digest,
        "model_details": show.get("details"), "model_capabilities": show.get("capabilities"),
        "ollama_version": health.get("ollama_version"), "think_mode": settings.think_mode,
        "llm_seed": settings.llm_seed, "temperature": settings.temperature, "num_ctx": settings.num_ctx,
        "max_steps": settings.max_steps, "simulation": None, "scenarios": [],
    }
    exit_code = 0
    async with McpToolClient() as mcp:
        report["mcp_server"] = {"name": mcp.server_name, "protocol_version": mcp.protocol_version}
        report["simulation"] = await mcp.read_resource_json("mova://simulation/context")
        agent = MovaAgent(llm, mcp, max_steps=settings.max_steps)
        for sid, category, prompt, checker in SCENARIOS:
            if only and sid not in only:
                continue
            print(f"\n=== {sid} ({category}) ===\n> {prompt}")
            t0 = time.perf_counter()
            r = await agent.run(prompt)
            elapsed = time.perf_counter() - t0
            checks = [("terminated within step bound", r.status in ("completed",), f"status={r.status}"),
                      ("no reasoning markers in reply", not REASONING_MARKERS.search(r.reply), "")]
            checks += checker(r)
            passed = all(c[1] for c in checks)
            exit_code |= 0 if passed else 1
            for e in r.trace:
                print(f"  [{e['step']}] {e['tool']} {json.dumps(e['arguments'], ensure_ascii=False)} -> {e['status']}: {e['summary']}")
            print(f"  reply: {r.reply}")
            for name, ok, detail in checks:
                print(f"  {'PASS' if ok else 'FAIL'}  {name}  {detail if not ok else ''}")
            print(f"  => {'PASS' if passed else 'FAIL'} in {elapsed:.1f}s ({r.llm_calls} LLM calls, {r.tool_calls} tool calls, {r.output_tokens} output tokens incl. hidden reasoning)")
            report["scenarios"].append({
                "id": sid, "category": category, "prompt": prompt, "result": "PASS" if passed else "FAIL",
                "elapsed_s": round(elapsed, 1), "status": r.status, "llm_calls": r.llm_calls,
                "tool_calls": r.tool_calls, "output_tokens": r.output_tokens,
                "reasoning_leaks_removed": r.reasoning_leaks_removed,
                "discovered_tools": r.discovered_tools,
                "trace": [{k: v for k, v in e.items() if k != "result"} | {"result_ok": (e["result"] or {}).get("ok") if isinstance(e["result"], dict) else None}
                          for e in r.trace],
                "final_answer": r.reply,
                "checks": [{"name": n, "passed": bool(ok), "detail": d} for n, ok, d in checks],
            })
    await llm.aclose()
    report["finished"] = datetime.now().isoformat(timespec="seconds")
    report["summary"] = {"passed": sum(s["result"] == "PASS" for s in report["scenarios"]), "total": len(report["scenarios"])}

    text = json.dumps(report, indent=2, ensure_ascii=False)
    # Note: the value "thinking" legitimately appears in model_capabilities; what must never be
    # persisted is a `thinking` *field* (reasoning content) anywhere in the report.
    assert not has_key(report, "thinking"), "thinking field must never be persisted"
    assert not REASONING_MARKERS.search(text), "reasoning markers must never be persisted"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime("%Y%m%d_%H%M%S")
    (OUT_DIR / f"acceptance_{stamp}.json").write_text(text, encoding="utf-8")
    (OUT_DIR / f"acceptance_{stamp}.md").write_text(to_markdown(report), encoding="utf-8")
    print(f"\nSUMMARY: {report['summary']['passed']}/{report['summary']['total']} scenarios passed")
    print(f"Saved: docs/test_results/phase1/acceptance_{stamp}.json and .md")
    return exit_code


def to_markdown(rep: dict) -> str:
    sim = rep["simulation"] or {}
    lines = [
        f"# Phase 1 acceptance run — {rep['started']}",
        "",
        f"- **Model:** `{rep['model']}` (digest `{(rep['model_digest'] or '')[:12]}`), real model, no mocks",
        f"- **Ollama:** {rep['ollama_version']} · think mode `{rep['think_mode']}` (reasoning hidden, never stored)",
        f"- **Sampling:** temperature {rep['temperature']}, seed {rep['llm_seed']}, num_ctx {rep['num_ctx']}, max steps {rep['max_steps']}",
        f"- **MCP server:** {rep['mcp_server']['name']} (protocol {rep['mcp_server']['protocol_version']}), stdio transport",
        f"- **Simulation:** {sim.get('day')} {sim.get('time')}, scenario `{sim.get('scenario_id')}`, seed {sim.get('seed')}",
        f"- **Result:** {rep['summary']['passed']}/{rep['summary']['total']} scenarios PASS",
        "",
        "| ID | Category | Result | Time (s) | LLM calls | Tool calls |",
        "|---|---|---|---|---|---|",
    ]
    for s in rep["scenarios"]:
        lines.append(f"| {s['id']} | {s['category']} | **{s['result']}** | {s['elapsed_s']} | {s['llm_calls']} | {s['tool_calls']} |")
    for s in rep["scenarios"]:
        lines += ["", f"## {s['id']} — {s['category']}: {s['result']}", "", f"> {s['prompt']}", "", "MCP trace:", ""]
        for e in s["trace"]:
            lines.append(f"- step {e['step']}: `{e['tool']}` `{json.dumps(e['arguments'], ensure_ascii=False)}` → {e['status']}: {e['summary']}")
        lines += ["", "Final answer:", "", "```text", s["final_answer"], "```", "", "Checks:", ""]
        for c in s["checks"]:
            lines.append(f"- {'PASS' if c['passed'] else 'FAIL'} — {c['name']}" + (f" ({c['detail']})" if c["detail"] else ""))
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated scenario IDs")
    ap.add_argument("--seed", type=int, default=None, help="LLM sampling seed (default: MOVA_LLM_SEED or none)")
    a = ap.parse_args()
    return asyncio.run(run(set(a.only.split(",")) if a.only else None, a.seed))


if __name__ == "__main__":
    sys.exit(main())
