"""Phase 1 real-model acceptance run (qwen3:4b via Ollama + real MCP server/client).

NO MOCKS: every scenario goes through the real local model and the real MCP protocol.
Results (tool calls, arguments, concise observations, final answers, timings, checks) are
saved to docs/test_results/phase1/. The model's reasoning ("thinking") is never saved; the
runner asserts that no reasoning markers appear in what it writes.

Usage:  .venv\\Scripts\\python.exe scripts\\phase1_acceptance.py [--only P1-S1,P1-S2] [--seed 452]
        [--model qwen3:4b-instruct --think-mode off --num-ctx 8192 --temperature 0.2 --label tag]
Model/sampling flags override the MOVA_* environment variables for this run only.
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
from mova.web.app import revision_note, task_state_from, task_state_note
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
    # Asking may be phrased as a question or an imperative ("Please clarify which one you mean").
    asks = re.search(r"\?|clarify|which one|specify|choose", r.reply, re.I) and re.search(r"station", r.reply, re.I)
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


def check_p3_whatif(r):
    calls = [e for e in r.trace if e["kind"] == "tool_call" and e["tool"] == "calculate_route_options"
             and isinstance(e["result"], dict) and e["result"].get("ok")]
    later = [e for e in calls if str(e["arguments"].get("departure_time", "")).startswith("18")]
    checks = [("route computed with departure_time 18:xx", bool(later), f"args={[e['arguments'] for e in calls]}")]
    if later:
        res = later[-1]["result"]
        car = next((o for o in res["options"] if o["route_id"].endswith(":car")), None)
        checks.append(("result tagged as what-if revision", res["scenario"]["what_if"] and res["scenario"]["time"].startswith("18"),
                       res["scenario"]["revision"]))
        checks.append(("answer quotes the 18:00 car time", car is not None and str(car["total_time_min"]) in numbers_in(r.reply),
                       f"car={car and car['total_time_min']}"))
    return checks


def check_p3_traffic(r):
    res = [x for x in results_of(r, "get_traffic_conditions") if x.get("ok")]
    checks = [("get_traffic_conditions called", bool(res), f"tools={tools_called(r)}")]
    if res:
        asd = next((x for x in res[-1]["roads"] if x["road"] == "ASD Avenue"), None)
        checks.append(("answer reports ASD Avenue level", asd is not None and asd["traffic_level"] in r.reply.lower(),
                       f"level={asd and asd['traffic_level']}"))
    return checks


def check_p4_budget(r):
    calls = [e for e in r.trace if e["kind"] == "tool_call" and e["tool"] == "calculate_route_options"
             and isinstance(e["result"], dict) and e["result"].get("ok")]
    budget = [e for e in calls if e["arguments"].get("max_fare_credits") in (2.5, "2.5")]
    checks = [("route computed with max_fare_credits 2.5", bool(budget), f"args={[e['arguments'] for e in calls]}")]
    if budget:
        res = budget[-1]["result"]
        rid = res["summary"].get("cheapest_motorised_valid_route_id") or res["summary"].get("fastest_valid_route_id")
        opt = next(o for o in res["options"] if o["route_id"] == rid)
        over = [o for o in res["options"] if not o["satisfies_all_constraints"]]
        checks.append(("answer recommends an option within budget", opt["label"].split(" + ")[0].lower() in r.reply.lower()
                       and str(opt["fare_credits"]).rstrip("0").rstrip(".") in r.reply, f"expected {opt['label']} {opt['fare_credits']} cr"))
        checks.append(("over-budget options not presented as within budget",
                       not re.search(r"(car|metro)[^.]{0,60}(within|meets|fits)[^.]{0,20}budget", r.reply, re.I),
                       f"{len(over)} options over budget"))
    return checks


def check_p4_car_cost(r):
    routes = [x for x in results_of(r, "calculate_route_options") if x.get("ok")]
    checks = [("calculate_route_options called", bool(routes), f"tools={tools_called(r)}")]
    if routes:
        car = next((o for o in routes[-1]["options"] if o["modes"] == ["car"]), None)
        nums = numbers_in(r.reply)
        checks.append(("answer quotes the car total cost", car is not None and str(car["fare_credits"]) in nums,
                       f"car={car and car['fare_credits']}"))
        checks.append(("answer explains parking/fuel components", bool(re.search(r"parking", r.reply, re.I))
                       and bool(re.search(r"fuel|operating", r.reply, re.I)), r.reply[:120]))
    return checks


def _turn_calls(r, tool):
    return [e for e in r.trace if e["kind"] == "tool_call" and e["tool"] == tool and isinstance(e["result"], dict)]


def check_p5_memory(r):
    calls = [e for e in _turn_calls(r, "calculate_route_options") if e["result"].get("ok")]
    hosp = [e for e in calls if e["arguments"].get("destination_id") == "loc_hospital"]
    checks = [("follow-up routed to the hospital", bool(hosp), f"args={[e['arguments'] for e in calls]}"),
              ("earlier 4-credit budget still applied", any(float(e["arguments"].get("max_fare_credits") or 0) == 4.0 for e in hosp),
               f"args={[e['arguments'] for e in hosp]}")]
    if hosp:
        res = hosp[-1]["result"]
        over = [o["label"] for o in res["options"] if not o["satisfies_all_constraints"]]
        checks.append(("over-budget options not recommended as within budget",
                       not re.search(r"(car)[^.]{0,60}(within|meets|fits)[^.]{0,20}budget", r.reply, re.I), f"over={over}"))
    return checks


def check_p5_replan(r):
    chk = [e for e in _turn_calls(r, "check_route") if e["result"].get("ok")]
    calc = [e for e in _turn_calls(r, "calculate_route_options") if e["result"].get("ok")]
    statuses = [e["result"]["status"] for e in chk]
    checks = [("route re-evaluated with tools after the disruption", bool(chk or calc), f"tools={tools_called(r)}"),
              ("disruption detected (blocked / no B1 options)", ("blocked" in statuses) or
               (bool(calc) and all(l.get("line") != "B1" for o in calc[-1]["result"]["options"] for l in o["legs"])),
               f"check_route={statuses}"),
              ("new plan calculated", bool(calc), f"tools={tools_called(r)}"),
              ("answer explains the bus line is unavailable",
               bool(re.search(r"suspend|not running|unavailable|no longer|blocked|out of service|askıya|çalışmıyor", r.reply, re.I)),
               r.reply[:160])]
    return checks


SCENARIOS = [
    ("P1-S1", "multi-tool + intermediate-result evaluation",
     "Find a route from my home to the university. Compare the cheapest and fastest options.", check_s1),
    ("P1-S2", "no-tool", "Explain what a public-transport transfer means.", check_s2),
    ("P1-S3", "ambiguous request", "Plan a trip from home to the station.", check_s3),
    ("P1-S4", "invalid request (unknown place)", "How do I get from home to the Moon Base?", check_s4),
    ("P1-S5", "single-tool", "What day and time is it in the simulation?", check_s5),
    ("P1-S6", "invalid constraint", "Find a route from home to the hospital with a budget of -5 credits.", check_s6),
    ("P1-S7", "Turkish request", "Evden üniversiteye en ucuz rota hangisi?", check_s7),
    ("P3-S1", "what-if departure time (time-dependent traffic)",
     "If I drive from home to the university at 18:00 instead, how long will it take?", check_p3_whatif),
    ("P3-S2", "current traffic on a road", "How busy is ASD Avenue right now?", check_p3_traffic),
    ("P4-S1", "tight budget (economics)", "I only have 2.5 credits. How can I get from home to the university?", check_p4_budget),
    ("P4-S2", "car cost explanation (economics)", "How much does it cost to drive from home to the hospital, and why?", check_p4_car_cost),
    ("P5-S1", "follow-up context (constraint memory)",
     ["I only have 4 credits. What is the best way from home to the university?", "And to the hospital?"], check_p5_memory),
    ("P5-S2", "intermediate result invalidates a route (replanning)",
     ["What is the fastest way from home to the university right now?",
      {"sim": {"action": "add_disruption", "kind": "line_suspension", "target": "B1"}},
      "Bus 1 seems to have a problem. Does my route still work?"], check_p5_replan),
]


async def run(only: set[str] | None, seed: int | None, overrides: dict[str, str], label: str | None,
              out_dir: Path) -> int:
    import os
    if seed is not None:
        os.environ["MOVA_LLM_SEED"] = str(seed)
    os.environ.update(overrides)
    # Fixed-seed Test Mode (seed 20261209, Monday 08:15) so runs are reproducible (D-017).
    os.environ.setdefault("MOVA_SIM_MODE", "test")
    os.environ.pop("MOVA_SIM_RESUME", None)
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
    warm_s = await llm.warm_up()
    report = {
        "label": label, "keep_alive": settings.keep_alive, "warm_up_s": round(warm_s, 2),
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
            steps = prompt if isinstance(prompt, list) else [prompt]
            print(f"\n=== {sid} ({category}) ===")
            history: list[dict] = []
            task_state = None
            revision = None
            earlier_turns: list[dict] = []
            t0 = time.perf_counter()
            for i, step in enumerate(steps):
                if isinstance(step, dict):  # dashboard action between turns (e.g. a disruption)
                    out = await mcp.call_tool("control_simulation", step["sim"])
                    print(f"  [dashboard] control_simulation {step['sim']} -> {'ok' if out.ok else out.data}")
                    continue
                print(f"> {step}")
                status = (await mcp.call_tool("control_simulation", {"action": "status"})).data
                note = revision_note(status) if history and revision and revision != status.get("revision") else None
                revision = status.get("revision")
                ctx = "\n".join(n for n in ((task_state_note(task_state) if history else None), note) if n) or None
                r = await agent.run(step, history, context_note=ctx, task_state=task_state)
                task_state = task_state_from(r.routes, task_state)
                history += [{"role": "user", "content": step}, {"role": "assistant", "content": r.reply}]
                if i < len(steps) - 1:
                    earlier_turns.append({"prompt": step, "reply": r.reply,
                                          "tools": [e["tool"] for e in r.trace if e["kind"] == "tool_call"]})
                    print(f"  (turn reply) {r.reply[:200]}")
            if any(isinstance(s, dict) for s in steps):
                await mcp.call_tool("control_simulation", {"action": "clear_disruptions"})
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
            gen_s = sum(m["eval_s"] for m in r.llm_metrics)
            pe_s = sum(m["prompt_eval_s"] for m in r.llm_metrics)
            pe_tok = r.prompt_tokens
            print(f"  => {'PASS' if passed else 'FAIL'} in {elapsed:.1f}s ({r.llm_calls} LLM calls, {r.tool_calls} tool calls, {r.output_tokens} output tokens incl. hidden reasoning)")
            report["scenarios"].append({
                "id": sid, "category": category, "prompt": prompt, "earlier_turns": earlier_turns,
                "result": "PASS" if passed else "FAIL",
                "elapsed_s": round(elapsed, 1), "status": r.status, "llm_calls": r.llm_calls,
                "tool_calls": r.tool_calls, "output_tokens": r.output_tokens,
                "reasoning_leaks_removed": r.reasoning_leaks_removed,
                "prompt_tokens": pe_tok, "prompt_eval_s": round(pe_s, 2), "generation_s": round(gen_s, 2),
                "gen_tokens_per_s": round(r.output_tokens / gen_s, 1) if gen_s else None,
                "prompt_tokens_per_s": round(pe_tok / pe_s, 1) if pe_s else None,
                "load_s": round(sum(m["load_s"] for m in r.llm_metrics), 2),
                "llm_metrics": r.llm_metrics,
                "discovered_tools": r.discovered_tools,
                "trace": [{k: v for k, v in e.items() if k != "result"} | {"result_ok": (e["result"] or {}).get("ok") if isinstance(e["result"], dict) else None}
                          for e in r.trace],
                "final_answer": r.reply,
                "checks": [{"name": n, "passed": bool(ok), "detail": d} for n, ok, d in checks],
            })
    try:
        ps = (await llm._client.get("/api/ps")).json().get("models", [])
        report["ollama_ps"] = [{k: m.get(k) for k in ("name", "size", "size_vram", "context_length")} for m in ps]
    except Exception:  # noqa: BLE001 - diagnostics only
        report["ollama_ps"] = None
    await llm.aclose()
    report["finished"] = datetime.now().isoformat(timespec="seconds")
    sc = report["scenarios"]
    report["summary"] = {"passed": sum(s["result"] == "PASS" for s in sc), "total": len(sc),
                         "total_elapsed_s": round(sum(s["elapsed_s"] for s in sc), 1),
                         "mean_elapsed_s": round(sum(s["elapsed_s"] for s in sc) / len(sc), 1) if sc else None,
                         "max_elapsed_s": max((s["elapsed_s"] for s in sc), default=None),
                         "llm_calls": sum(s["llm_calls"] for s in sc)}

    text = json.dumps(report, indent=2, ensure_ascii=False)
    # Note: the value "thinking" legitimately appears in model_capabilities; what must never be
    # persisted is a `thinking` *field* (reasoning content) anywhere in the report.
    assert not has_key(report, "thinking"), "thinking field must never be persisted"
    assert not REASONING_MARKERS.search(text), "reasoning markers must never be persisted"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime("%Y%m%d_%H%M%S") + (f"_{label}" if label else "")
    (out_dir / f"acceptance_{stamp}.json").write_text(text, encoding="utf-8")
    (out_dir / f"acceptance_{stamp}.md").write_text(to_markdown(report), encoding="utf-8")
    print(f"\nSUMMARY: {report['summary']['passed']}/{report['summary']['total']} scenarios passed, "
          f"total {report['summary']['total_elapsed_s']}s, max {report['summary']['max_elapsed_s']}s")
    saved = out_dir / f"acceptance_{stamp}"
    print(f"Saved: {saved.relative_to(ROOT).as_posix() if saved.is_relative_to(ROOT) else saved}.json and .md")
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
        f"- **Keep-alive:** {rep.get('keep_alive')} · warm-up {rep.get('warm_up_s')} s · label `{rep.get('label')}`",
        f"- **Result:** {rep['summary']['passed']}/{rep['summary']['total']} scenarios PASS, "
        f"total {rep['summary'].get('total_elapsed_s')} s",
        "",
        "| ID | Category | Result | Time (s) | LLM calls | Tool calls | Prompt tok | Output tok | Gen tok/s | Prompt tok/s |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in rep["scenarios"]:
        lines.append(f"| {s['id']} | {s['category']} | **{s['result']}** | {s['elapsed_s']} | {s['llm_calls']} | "
                     f"{s['tool_calls']} | {s.get('prompt_tokens')} | {s['output_tokens']} | {s.get('gen_tokens_per_s')} | "
                     f"{s.get('prompt_tokens_per_s')} |")
    for s in rep["scenarios"]:
        lines += ["", f"## {s['id']} — {s['category']}: {s['result']}", "", "> " + (" → ".join(p if isinstance(p, str) else f"[dashboard: {p['sim']}]" for p in s['prompt'])
                  if isinstance(s['prompt'], list) else s['prompt']),
                  *[f"> (earlier reply) {t['reply'][:300]}" for t in s.get('earlier_turns', [])], "", "MCP trace (final turn):", ""]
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
    ap.add_argument("--model")
    ap.add_argument("--think-mode", choices=["hidden", "off"])
    ap.add_argument("--num-ctx", type=int)
    ap.add_argument("--temperature", type=float)
    ap.add_argument("--label", help="suffix for the result file name")
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    a = ap.parse_args()
    env = {"MOVA_MODEL": a.model, "MOVA_THINK_MODE": a.think_mode,
           "MOVA_NUM_CTX": None if a.num_ctx is None else str(a.num_ctx),
           "MOVA_TEMPERATURE": None if a.temperature is None else str(a.temperature)}
    overrides = {k: v for k, v in env.items() if v is not None}
    return asyncio.run(run(set(a.only.split(",")) if a.only else None, a.seed, overrides, a.label, Path(a.out_dir).resolve()))


if __name__ == "__main__":
    sys.exit(main())
