"""Bounded MOVA agent loop.

The LLM decides whether to call tools, which ones and with what arguments, evaluates each
observation and decides when the task is complete. The loop only executes the requested calls
through MCP, records a trace, and enforces safety bounds (max steps, unknown tools, duplicates).
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from mova.agent.grounding import ungrounded_constraints
from mova.agent.prompts import FINAL_ANSWER_NUDGE, SYSTEM_PROMPT
from mova.agent.trace import TraceEvent, redact, summarize_result
from mova.llm.ollama_client import LLMResponse, LLMUnavailableError, tool_specs_to_ollama
from mova.mcp_client.client import ToolCallOutcome, ToolSpec

FALLBACK_ANSWER = (
    "Sorry, I could not produce a reliable answer for this request. Please try rephrasing it."
)


class ChatModel(Protocol):
    async def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse: ...


class ToolClient(Protocol):
    async def list_tools(self) -> list[ToolSpec]: ...
    async def call_tool(self, name: str, arguments: dict[str, Any] | None) -> ToolCallOutcome: ...


@dataclass
class AgentResult:
    reply: str
    status: str                                   # completed | max_steps | no_answer | llm_unavailable
    llm_calls: int = 0
    tool_calls: int = 0
    trace: list[dict] = field(default_factory=list)
    routes: dict | None = None                    # latest successful calculate_route_options result
    discovered_tools: list[str] = field(default_factory=list)
    output_tokens: int = 0
    llm_seconds: float = 0.0
    reasoning_leaks_removed: int = 0              # times the sanitiser stripped leaked reasoning
    prompt_tokens: int = 0
    llm_metrics: list[dict] = field(default_factory=list)  # per-call token counts and timings

    def to_dict(self) -> dict[str, Any]:
        return {
            "reply": self.reply, "status": self.status, "llm_calls": self.llm_calls,
            "tool_calls": self.tool_calls, "trace": self.trace, "routes": self.routes,
            "discovered_tools": self.discovered_tools, "output_tokens": self.output_tokens,
            "llm_seconds": round(self.llm_seconds, 2), "reasoning_leaks_removed": self.reasoning_leaks_removed,
            "prompt_tokens": self.prompt_tokens, "llm_metrics": self.llm_metrics,
        }


def _leg_text(leg: dict) -> str:
    mode = leg.get("mode", "?")
    dist = leg.get("distance_m")
    km = f"{dist / 1000:.1f} km" if isinstance(dist, (int, float)) and dist >= 1000 else f"{dist} m"
    if mode in ("bus", "metro"):
        wait = f", wait {leg.get('wait_min')} min" if leg.get("wait_min") else ""
        return f"{leg.get('line_name') or mode} {leg.get('from_name')} -> {leg.get('to_name')} ({leg.get('time_min')} min{wait})"
    via = leg.get("roads") or []
    via_txt = f" via {', '.join(via[:3])}" if via else ""
    return f"{mode} {km} to {leg.get('to_name')}{via_txt} ({leg.get('time_min')} min)"


def compact_for_llm(tool: str, data: Any) -> Any:
    """Shrink route results for the model while keeping every number it may quote unchanged.

    The dashboard always receives the full, authoritative tool result; the model receives the same
    values with map-only detail (node paths, IDs, per-leg geometry) removed, because prompt length
    dominates local inference time (docs/DECISIONS.md D-012).
    """
    if tool != "calculate_route_options" or not isinstance(data, dict) or "options" not in data:
        return data
    keep = ("route_id", "label", "total_time_min", "arrival_time", "fare_credits", "walking_distance_m",
            "transfers", "traffic_delay_min", "traffic_exposure", "reliability", "satisfies_all_constraints")
    options = []
    for opt in data["options"]:
        o = {k: opt.get(k) for k in keep if k in opt}
        violated = [name for name, c in (opt.get("constraints") or {}).items()
                    if isinstance(c, dict) and c.get("satisfied") is False]
        if violated:
            o["violated_constraints"] = violated
        o["legs"] = [_leg_text(leg) for leg in opt.get("legs", [])]
        costs = {}
        for leg in opt.get("legs", []):
            for k, v in (leg.get("cost_breakdown") or {}).items():
                costs[k] = round(costs.get(k, 0) + v, 2)
        if costs:
            o["cost_breakdown"] = costs
        options.append(o)
    by_id = {o["route_id"]: o for o in options}
    summary = data.get("summary") or {}
    highlights = {}
    for key, label in (("fastest_route_id", "fastest"), ("cheapest_route_id", "cheapest"),
                       ("fastest_valid_route_id", "fastest_meeting_all_constraints"),
                       ("cheapest_valid_route_id", "cheapest_meeting_all_constraints"),
                       ("least_traffic_exposure_route_id", "least_traffic_exposure"),
                       ("fewest_transfers_route_id", "fewest_transfers")):
        o = by_id.get(summary.get(key))
        if o:
            highlights[label] = {k: o[k] for k in ("route_id", "label", "total_time_min", "arrival_time", "fare_credits")}
    scen = data.get("scenario") or {}
    slim = {"ok": data.get("ok", True), "departure_time": data.get("simulation_time"),
            "traffic_period": scen.get("period"), "what_if": bool(scen.get("what_if")),
            "highlights": highlights, "options": options}
    if data.get("notes"):
        slim["notes"] = data["notes"]
    return slim

class MovaAgent:
    def __init__(self, llm: ChatModel, tools: ToolClient, max_steps: int = 6, system_prompt: str = SYSTEM_PROMPT):
        self.llm = llm
        self.tools = tools
        self.max_steps = max_steps
        self.system_prompt = system_prompt

    async def run(self, user_text: str, history: list[dict] | None = None,
                  context_note: str | None = None) -> AgentResult:
        """Run one bounded agent turn. `context_note` (optional) is a system note placed before the
        user message, e.g. that the simulation state changed since earlier answers."""
        result = AgentResult(reply="", status="completed")
        trace: list[TraceEvent] = []

        # 1. Runtime tool discovery through MCP (tools/list).
        specs = [s for s in await self.tools.list_tools() if not getattr(s, "for_dashboard_only", False)]
        tool_names = {s.name for s in specs}
        result.discovered_tools = sorted(tool_names)
        trace.append(TraceEvent(step=0, kind="discovery", tool="tools/list", status="ok",
                                summary=f"{len(specs)} tools discovered: {', '.join(sorted(tool_names))}"))
        ollama_tools = tool_specs_to_ollama(specs)

        messages: list[dict] = [{"role": "system", "content": self.system_prompt}]
        messages += [m for m in (history or []) if m.get("role") in ("user", "assistant")]
        if context_note:
            messages.append({"role": "system", "content": context_note})
        messages.append({"role": "user", "content": user_text})

        user_texts = [m.get("content", "") for m in messages if m.get("role") == "user"]
        seen: dict[str, int] = {}
        nudged = False
        final: str | None = None
        try:
            step = 0
            while step < self.max_steps:
                step += 1
                resp = await self._chat(result, messages, ollama_tools)
                if not resp.tool_calls:
                    if resp.content:
                        final = resp.content
                        break
                    if not nudged:  # empty answer (e.g. generation budget spent): ask once more
                        nudged = True
                        messages.append({"role": "user", "content": FINAL_ANSWER_NUDGE})
                        continue
                    break
                messages.append({
                    "role": "assistant", "content": resp.content,
                    "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments}} for c in resp.tool_calls],
                })
                for call in resp.tool_calls:
                    observation = await self._execute(step, call.name, call.arguments, tool_names, seen, trace, result,
                                                      user_texts)
                    messages.append({"role": "tool", "tool_name": call.name,
                                     "content": json.dumps(compact_for_llm(call.name, observation), ensure_ascii=False,
                                                         separators=(",", ":"))})
            else:
                # Step budget exhausted: one final call without tools.
                result.status = "max_steps"
                messages.append({"role": "user", "content": FINAL_ANSWER_NUDGE})
                resp = await self._chat(result, messages, None)
                final = resp.content or None
        except LLMUnavailableError as exc:
            result.status = "llm_unavailable"
            final = f"The local language model is unavailable: {exc}"

        if not final:
            result.status = "no_answer" if result.status == "completed" else result.status
            final = FALLBACK_ANSWER
        result.reply = final
        result.trace = [e.to_dict() for e in trace]
        return result

    async def _chat(self, result: AgentResult, messages: list[dict], tools: list[dict] | None) -> LLMResponse:
        resp = await self.llm.chat(messages, tools)
        result.llm_calls += 1
        result.output_tokens += resp.output_tokens
        result.llm_seconds += resp.duration_s
        result.prompt_tokens += resp.prompt_tokens
        result.llm_metrics.append({
            "prompt_tokens": resp.prompt_tokens, "output_tokens": resp.output_tokens,
            "wall_s": round(resp.duration_s, 3), "load_s": resp.load_s,
            "prompt_eval_s": resp.prompt_eval_s, "eval_s": resp.eval_s,
            "tool_calls": len(resp.tool_calls),
        })
        if resp.reasoning_removed_from_content:
            result.reasoning_leaks_removed += 1
        return resp

    async def _execute(self, step: int, name: str, arguments: dict, tool_names: set[str],
                       seen: dict[str, int], trace: list[TraceEvent], result: AgentResult,
                       user_texts: list[str] | None = None) -> Any:
        # Empty optional values mean "no constraint"; drop them so they are not sent or checked.
        args = {k: v for k, v in (arguments or {}).items() if v not in (None, [], "")}
        if name not in tool_names:
            obs = {"ok": False, "error": {"code": "unknown_tool",
                                          "message": f"No tool named '{name}'. Available: {sorted(tool_names)}"}}
            trace.append(TraceEvent(step, "tool_call", name, redact(args), "rejected", 0.0, summarize_result(name, obs), obs))
            return obs
        if name == "calculate_route_options" and user_texts is not None:
            invented = ungrounded_constraints(args, user_texts)
            if invented:
                obs = {"ok": False, "error": {
                    "code": "ungrounded_constraint",
                    "message": (f"Not executed: the user never stated {', '.join(invented)}. Call "
                                "calculate_route_options again without these arguments, or ask the user.")}}
                trace.append(TraceEvent(step, "tool_call", name, redact(args), "rejected", 0.0,
                                        summarize_result(name, obs), obs))
                return obs
        key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
        if key in seen:
            obs = {"ok": False, "error": {"code": "duplicate_call",
                                          "message": f"This exact call was already made at step {seen[key]}; reuse that result."}}
            trace.append(TraceEvent(step, "tool_call", name, redact(args), "rejected", 0.0, summarize_result(name, obs), obs))
            return obs
        seen[key] = step
        outcome = await self.tools.call_tool(name, args)
        result.tool_calls += 1
        status = "ok" if outcome.ok else "error"
        trace.append(TraceEvent(step, "tool_call", name, redact(args), status, outcome.duration_ms,
                                summarize_result(name, outcome.data), outcome.data))
        if name == "calculate_route_options" and outcome.ok:
            result.routes = outcome.data
        return outcome.data
