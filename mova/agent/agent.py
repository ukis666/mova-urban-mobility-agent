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

    def to_dict(self) -> dict[str, Any]:
        return {
            "reply": self.reply, "status": self.status, "llm_calls": self.llm_calls,
            "tool_calls": self.tool_calls, "trace": self.trace, "routes": self.routes,
            "discovered_tools": self.discovered_tools, "output_tokens": self.output_tokens,
            "llm_seconds": round(self.llm_seconds, 2), "reasoning_leaks_removed": self.reasoning_leaks_removed,
        }


def compact_for_llm(tool: str, data: Any) -> Any:
    """Drop map-only fields (node paths, node IDs) to keep observations small for the model."""
    if tool != "calculate_route_options" or not isinstance(data, dict) or "options" not in data:
        return data
    slim = copy.deepcopy(data)
    for opt in slim["options"]:
        for leg in opt.get("legs", []):
            for k in ("path", "from", "to", "line"):
                leg.pop(k, None)
    return slim


class MovaAgent:
    def __init__(self, llm: ChatModel, tools: ToolClient, max_steps: int = 6, system_prompt: str = SYSTEM_PROMPT):
        self.llm = llm
        self.tools = tools
        self.max_steps = max_steps
        self.system_prompt = system_prompt

    async def run(self, user_text: str, history: list[dict] | None = None) -> AgentResult:
        result = AgentResult(reply="", status="completed")
        trace: list[TraceEvent] = []

        # 1. Runtime tool discovery through MCP (tools/list).
        specs = await self.tools.list_tools()
        tool_names = {s.name for s in specs}
        result.discovered_tools = sorted(tool_names)
        trace.append(TraceEvent(step=0, kind="discovery", tool="tools/list", status="ok",
                                summary=f"{len(specs)} tools discovered: {', '.join(sorted(tool_names))}"))
        ollama_tools = tool_specs_to_ollama(specs)

        messages: list[dict] = [{"role": "system", "content": self.system_prompt}]
        messages += [m for m in (history or []) if m.get("role") in ("user", "assistant")]
        messages.append({"role": "user", "content": user_text})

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
                    observation = await self._execute(step, call.name, call.arguments, tool_names, seen, trace, result)
                    messages.append({"role": "tool", "tool_name": call.name,
                                     "content": json.dumps(compact_for_llm(call.name, observation), ensure_ascii=False)})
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
        if resp.reasoning_removed_from_content:
            result.reasoning_leaks_removed += 1
        return resp

    async def _execute(self, step: int, name: str, arguments: dict, tool_names: set[str],
                       seen: dict[str, int], trace: list[TraceEvent], result: AgentResult) -> Any:
        args = {k: v for k, v in (arguments or {}).items() if v is not None}
        if name not in tool_names:
            obs = {"ok": False, "error": {"code": "unknown_tool",
                                          "message": f"No tool named '{name}'. Available: {sorted(tool_names)}"}}
            trace.append(TraceEvent(step, "tool_call", name, redact(args), "rejected", 0.0, summarize_result(name, obs), obs))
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
