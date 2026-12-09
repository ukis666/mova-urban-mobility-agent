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

from mova.agent.answer_check import unsupported_values, unsupported_claims
from mova.agent.fallback import render_route_summary
from mova.agent.grounding import conversation_constraints, ungrounded_constraints
from mova.agent.prompts import ANSWER_CHECK_NUDGE, FINAL_ANSWER_NUDGE, PLACE_CHECK_NUDGE, REPLAN_NUDGE, SYSTEM_PROMPT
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
    grounding_warnings: list[str] = field(default_factory=list)  # values still unverified after correction
    fallback_used: bool = False                   # answer replaced by the verified route summary

    def to_dict(self) -> dict[str, Any]:
        return {
            "reply": self.reply, "status": self.status, "llm_calls": self.llm_calls,
            "tool_calls": self.tool_calls, "trace": self.trace, "routes": self.routes,
            "discovered_tools": self.discovered_tools, "output_tokens": self.output_tokens,
            "llm_seconds": round(self.llm_seconds, 2), "reasoning_leaks_removed": self.reasoning_leaks_removed,
            "prompt_tokens": self.prompt_tokens, "llm_metrics": self.llm_metrics,
            "grounding_warnings": self.grounding_warnings, "fallback_used": self.fallback_used,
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
    if mode == "car":
        return (f"car {km} to {leg.get('to_name')}{via_txt} ({leg.get('time_min')} min incl. "
                f"{leg.get('parking_access_min')} min parking access)")
    return f"{mode} {km} to {leg.get('to_name')}{via_txt} ({leg.get('time_min')} min)"


def suggest_route_call(trace: list, task_state: dict | None, user_texts: list[str]) -> dict | None:
    """Arguments for a route calculation the answer needs but the model did not make: locations
    resolved in this turn, completed from the conversation's current trip, plus stated constraints."""
    resolved = [e.result["location"]["location_id"] for e in trace
                if e.tool == "resolve_location" and isinstance(e.result, dict) and e.result.get("status") == "resolved"]
    trip = task_state or {}
    origin = (trip.get("origin") or {}).get("location_id")
    dest = (trip.get("destination") or {}).get("location_id")
    if len(resolved) >= 2:
        origin, dest = resolved[0], resolved[-1]
    elif resolved and origin and resolved[0] != origin:
        dest = resolved[0]
    if not (origin and dest) or origin == dest:
        return None
    return {"origin_id": origin, "destination_id": dest, **conversation_constraints(user_texts)}


def compact_for_llm(tool: str, data: Any) -> Any:
    """Shrink route results for the model while keeping every number it may quote unchanged.

    The dashboard always receives the full, authoritative tool result; the model receives the same
    values with map-only detail (node paths, IDs, per-leg geometry) removed, because prompt length
    dominates local inference time (docs/DECISIONS.md D-012).
    """
    if tool != "calculate_route_options" or not isinstance(data, dict) or "options" not in data:
        return data
    keep = ("route_id", "label", "total_time_min", "arrival_time", "fare_credits", "cost_breakdown",
            "walking_distance_m", "transfers", "traffic_delay_min", "traffic_exposure", "delay_risk_min",
            "reliability", "satisfies_all_constraints")
    options = []
    for opt in data["options"]:
        o = {k: opt.get(k) for k in keep if k in opt}
        violated = [name for name, c in (opt.get("constraints") or {}).items()
                    if isinstance(c, dict) and c.get("satisfied") is False]
        if violated:
            o["violated_constraints"] = violated
        o["legs"] = [_leg_text(leg) for leg in opt.get("legs", [])]
        if not o.get("cost_breakdown"):
            o.pop("cost_breakdown", None)
        options.append(o)
    by_id = {o["route_id"]: o for o in options}
    summary = data.get("summary") or {}
    highlights = {}
    constrained = any(opt.get("constraints") for opt in data["options"])
    pairs = [("fastest_route_id", "fastest"), ("cheapest_route_id", "cheapest"),
             ("cheapest_motorised_route_id", "cheapest_motorised"),
             ("cheapest_transit_route_id", "cheapest_public_transport"), ("most_reliable_route_id", "most_reliable"),
             ("fewest_transfers_route_id", "fewest_transfers"), ("least_walking_route_id", "least_walking"),
             ("best_match_route_id", "best_match_for_preference")]
    if constrained:
        pairs += [("fastest_valid_route_id", "fastest_meeting_all_constraints"),
                  ("cheapest_valid_route_id", "cheapest_meeting_all_constraints")]
    for key, label in pairs:
        o = by_id.get(summary.get(key))
        if o:
            highlights[label] = {k: o[k] for k in ("route_id", "label", "total_time_min", "arrival_time", "fare_credits")}
    scen = data.get("scenario") or {}
    slim = {"ok": data.get("ok", True), "departure_time": data.get("simulation_time"),
            "traffic_period": scen.get("period"), "what_if": bool(scen.get("what_if")),
            "highlights": highlights, "options": options}
    if constrained:
        slim["feasible_option_count"] = summary.get("feasible_option_count")
    if data.get("added_stated_constraints"):
        slim["added_stated_constraints"] = data["added_stated_constraints"]
    if data.get("dropped_unstated_arguments"):
        slim["dropped_unstated_arguments"] = data["dropped_unstated_arguments"]
        slim["dropped_note"] = data.get("dropped_note")
    notes = [n for n in data.get("notes", []) if n.startswith(("No option", "Walking cannot", "fare_credits is"))]
    if notes:
        slim["notes"] = notes
    return slim

class MovaAgent:
    def __init__(self, llm: ChatModel, tools: ToolClient, max_steps: int = 6, system_prompt: str = SYSTEM_PROMPT):
        self.llm = llm
        self.tools = tools
        self.max_steps = max_steps
        self.system_prompt = system_prompt

    async def run(self, user_text: str, history: list[dict] | None = None,
                  context_note: str | None = None, task_state: dict | None = None) -> AgentResult:
        """Run one bounded agent turn. `context_note` (optional) is a system note placed before the
        user message, e.g. that the simulation state changed since earlier answers. `task_state`
        (optional) is the conversation's current trip (origin, destination, constraints)."""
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
        # Evidence for the answer check: user messages, earlier answers, this turn's tool results.
        evidence: list[str] = user_texts + [m.get("content", "") for m in history or [] if m.get("role") == "assistant"]
        seen: dict[str, int] = {}
        nudged = False
        corrected = False
        pending_replan: dict | None = None   # check_route reported a non-ok route; no new plan yet
        replan_nudged = False
        final: str | None = None
        try:
            step = 0
            while step < self.max_steps:
                step += 1
                resp = await self._chat(result, messages, ollama_tools)
                if not resp.tool_calls:
                    if resp.content and pending_replan and not replan_nudged and step < self.max_steps:
                        # Observation-driven replanning (brief §13.7): the answer may not stop at
                        # "the route is blocked"; one bounded request to calculate the new plan.
                        replan_nudged = True
                        trace.append(TraceEvent(step, "validation", "replan_check", {}, "rejected", 0.0,
                                                "answer ended before replanning: check_route reported the route is not valid",
                                                None))
                        messages.append({"role": "assistant", "content": resp.content})
                        messages.append({"role": "user", "content": REPLAN_NUDGE.format(
                            args=json.dumps(pending_replan, ensure_ascii=False))})
                        continue
                    if resp.content:
                        unsupported = unsupported_values(resp.content, evidence) + unsupported_claims(
                            resp.content, result.routes,
                            [e.result.get("status") for e in trace if e.tool == "resolve_location" and isinstance(e.result, dict)])
                        if unsupported and not corrected and step < self.max_steps:
                            # One bounded correction attempt (brief §13.6); tools stay available.
                            corrected = True
                            trace.append(TraceEvent(step, "validation", "answer_check", {}, "rejected", 0.0,
                                                    f"answer not sent: unsupported values/claims: {', '.join(unsupported[:6])}",
                                                    {"unsupported_values": unsupported}))
                            messages.append({"role": "assistant", "content": resp.content})
                            nudge = (PLACE_CHECK_NUDGE if all("resolve_location" in u for u in unsupported)
                                     else ANSWER_CHECK_NUDGE.format(values=", ".join(unsupported[:6])))
                            suggestion = suggest_route_call(trace, task_state, user_texts)
                            if suggestion and not result.routes:
                                nudge += f" Suggested call: calculate_route_options {json.dumps(suggestion)}."
                            messages.append({"role": "user", "content": nudge})
                            continue
                        if unsupported and result.routes:
                            # Transparent grounded fallback built from the verified route data.
                            result.grounding_warnings = unsupported
                            result.fallback_used = True
                            trace.append(TraceEvent(step, "validation", "answer_check", {}, "error", 0.0,
                                                    f"answer replaced by a verified summary; unverified values: {', '.join(unsupported[:6])}",
                                                    {"unsupported_values": unsupported}))
                            final = render_route_summary(result.routes, user_text)
                            break
                        if unsupported:
                            result.grounding_warnings = unsupported
                            trace.append(TraceEvent(step, "validation", "answer_check", {}, "error", 0.0,
                                                    f"answer still contains unverified values: {', '.join(unsupported[:6])}",
                                                    {"unsupported_values": unsupported}))
                        elif corrected:
                            trace.append(TraceEvent(step, "validation", "answer_check", {}, "ok", 0.0,
                                                    "corrected answer: all checked values come from tool results", None))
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
                    evidence.append(json.dumps(observation, ensure_ascii=False))
                    if call.name == "check_route" and isinstance(observation, dict) and observation.get("replan_with"):
                        pending_replan = observation["replan_with"]
                    elif call.name == "calculate_route_options" and isinstance(observation, dict) and observation.get("ok"):
                        pending_replan = None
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
        dropped: list[str] = []
        added: list[str] = []
        if name == "calculate_route_options" and user_texts is not None:
            # Arguments the user never stated are removed before execution (D-013, D-020); the
            # model is told which ones, and the trace shows it.
            dropped = ungrounded_constraints(args, user_texts)
            for item in dropped:
                args.pop(item.split("=", 1)[0], None)
            # Hard constraints the user stated (budget, walking, transfers persist across turns; a
            # deadline only from the latest message) but not passed are added, so a route that
            # violates them is never presented as feasible (brief section 13.6).
            for k, v in conversation_constraints(user_texts or []).items():
                if k not in args:
                    args[k] = v
                    added.append(f"{k}={v}")
        # `preference` only marks best_match; the options are identical, so it does not make a call new.
        key_args = {k: v for k, v in args.items() if not (name == "calculate_route_options" and k == "preference")}
        key = name + json.dumps(key_args, sort_keys=True, ensure_ascii=False)
        if key in seen:
            obs = {"ok": False, "error": {"code": "duplicate_call",
                                          "message": f"The same call was already made at step {seen[key]}; reuse that "
                                                     "result (all options and highlights are in it)."}}
            trace.append(TraceEvent(step, "tool_call", name, redact(args), "rejected", 0.0, summarize_result(name, obs), obs))
            return obs
        seen[key] = step
        outcome = await self.tools.call_tool(name, args)
        result.tool_calls += 1
        status = "ok" if outcome.ok else "error"
        summary = summarize_result(name, outcome.data)
        if added:
            summary = f"added stated constraints {', '.join(added)}; " + summary
        if dropped:
            summary = f"executed without unstated arguments {', '.join(dropped)}; " + summary
        trace.append(TraceEvent(step, "tool_call", name, redact(args), status, outcome.duration_ms,
                                summary, outcome.data))
        if name == "calculate_route_options" and outcome.ok:
            result.routes = outcome.data
        if (dropped or added) and isinstance(outcome.data, dict):
            extra: dict[str, Any] = {}
            if dropped:
                extra |= {"dropped_unstated_arguments": dropped,
                          "dropped_note": "These arguments were not stated by the user and were ignored."}
            if added:
                extra["added_stated_constraints"] = added
            return {**outcome.data, **extra}
        return outcome.data
