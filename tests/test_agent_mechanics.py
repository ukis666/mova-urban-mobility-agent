"""Agent loop mechanics with a SCRIPTED FAKE LLM (MOCKED MODEL) and the REAL MCP server.

These tests check loop bookkeeping only (discovery, execution via MCP, duplicate guard,
unknown-tool guard, step bound, thinking hygiene). They are NOT acceptance tests; real-model
behaviour is tested by scripts/phase1_acceptance.py with qwen3:4b.
"""

import pytest

from mova.agent import MovaAgent
from mova.llm.ollama_client import LLMResponse, LLMToolCall
from mova.mcp_client import McpToolClient


class ScriptedLLM:
    def __init__(self, script):
        self.script = list(script)
        self.seen_messages = []
        self.seen_tools = []

    async def chat(self, messages, tools=None):
        self.seen_messages.append([dict(m) for m in messages])
        self.seen_tools.append(tools)
        return self.script.pop(0) if self.script else LLMResponse(content="done")


def with_mcp(fn):
    """Run the test body inside one MCP client session (opened and closed in the same task)."""
    async def wrapper():
        async with McpToolClient() as client:
            await fn(client)
    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


@with_mcp
async def test_tool_results_flow_back_and_routes_exposed(mcp):
    llm = ScriptedLLM([
        LLMResponse(content="", tool_calls=[LLMToolCall("resolve_location", {"query": "home"}),
                                            LLMToolCall("resolve_location", {"query": "university"})]),
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options",
                                                        {"origin_id": "loc_home", "destination_id": "loc_university"})]),
        LLMResponse(content="Take the metro."),
    ])
    r = await MovaAgent(llm, mcp).run("route home to uni")
    assert r.status == "completed" and r.reply == "Take the metro."
    assert r.tool_calls == 3 and r.llm_calls == 3
    assert r.trace[0]["kind"] == "discovery"
    assert [e["tool"] for e in r.trace[1:]] == ["resolve_location", "resolve_location", "calculate_route_options"]
    assert r.routes and r.routes["summary"]["fastest_route_id"]
    # tools offered to the model come from runtime discovery
    assert {t["function"]["name"] for t in llm.seen_tools[0]} >= {"resolve_location", "calculate_route_options"}
    # the last model call saw the structured tool observation, compacted (no node paths)
    tool_msgs = [m for m in llm.seen_messages[-1] if m["role"] == "tool"]
    assert len(tool_msgs) == 3 and '"path"' not in tool_msgs[-1]["content"]


@with_mcp
async def test_no_tool_answer(mcp):
    r = await MovaAgent(ScriptedLLM([LLMResponse(content="A transfer is a change of vehicle.")]), mcp).run("what is a transfer")
    assert r.status == "completed" and r.tool_calls == 0


@with_mcp
async def test_duplicate_and_unknown_tools_are_rejected(mcp):
    call = LLMToolCall("resolve_location", {"query": "home"})
    llm = ScriptedLLM([
        LLMResponse(content="", tool_calls=[call]),
        LLMResponse(content="", tool_calls=[call, LLMToolCall("teleport", {})]),
        LLMResponse(content="ok"),
    ])
    r = await MovaAgent(llm, mcp).run("x")
    statuses = [(e["tool"], e["status"]) for e in r.trace[1:]]
    assert statuses == [("resolve_location", "ok"), ("resolve_location", "rejected"), ("teleport", "rejected")]
    assert r.tool_calls == 1


@with_mcp
async def test_step_bound_terminates(mcp):
    script = [LLMResponse(content="", tool_calls=[LLMToolCall("resolve_location", {"query": f"place {i}"})]) for i in range(3)]
    llm = ScriptedLLM(script + [LLMResponse(content="final summary")])
    r = await MovaAgent(llm, mcp, max_steps=3).run("loop forever")
    assert r.status == "max_steps" and r.llm_calls == 4 and r.reply == "final summary"
    assert llm.seen_tools[-1] is None  # final call offers no tools


@with_mcp
async def test_empty_answer_falls_back_without_leaking(mcp):
    llm = ScriptedLLM([LLMResponse(content=""), LLMResponse(content="")])
    r = await MovaAgent(llm, mcp).run("x")
    assert r.status == "no_answer" and "think" not in r.reply.lower()


# ---- argument grounding guard (D-013) --------------------------------------------------------

def test_grounding_rejects_invented_constraints():
    from mova.agent.grounding import ungrounded_constraints
    assert ungrounded_constraints({"max_fare_credits": 10, "arrive_by": "18:00"},
                                  ["Find a route from home to the university."]) == \
        ["max_fare_credits=10", "arrive_by=18:00"]


def test_grounding_accepts_stated_constraints():
    from mova.agent.grounding import ungrounded_constraints
    texts = ["I need to arrive before 9 am, budget 15 credits, walk at most 1 km, no transfers, avoid the bus."]
    args = {"max_fare_credits": 15, "arrive_by": "09:00", "max_walking_m": 1000, "max_transfers": 0,
            "avoid_modes": ["bus"]}
    assert ungrounded_constraints(args, texts) == []
    assert ungrounded_constraints({"max_fare_credits": -5}, ["budget of -5 credits"]) == []
    assert ungrounded_constraints({"max_transfers": 0}, ["Aktarmasız gitmek istiyorum"]) == []
    # constraints stated in an earlier turn of the conversation remain valid
    assert ungrounded_constraints({"max_fare_credits": 8}, ["My budget is 8 credits.", "Now to the mall."]) == []


@with_mcp
async def test_dashboard_tool_hidden_and_context_note_placed(mcp):
    llm = ScriptedLLM([LLMResponse(content="ok")])
    r = await MovaAgent(llm, mcp).run("route?", [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}],
                                      context_note="[MOVA system note] state changed")
    assert "control_simulation" not in r.discovered_tools
    assert "control_simulation" not in {t["function"]["name"] for t in llm.seen_tools[0]}
    roles = [m["role"] for m in llm.seen_messages[0]]
    assert roles == ["system", "user", "assistant", "system", "user"]


def test_grounding_what_if_departure():
    from mova.agent.grounding import ungrounded_constraints
    assert ungrounded_constraints({"departure_time": "18:00"}, ["What if I leave at 18:00?"]) == []
    assert ungrounded_constraints({"departure_time": "17:30"}, ["Route home to uni"]) == ["departure_time=17:30"]
    assert ungrounded_constraints({"departure_day": "Saturday"}, ["Cumartesi günü evden stadyuma"]) == []
    assert ungrounded_constraints({"departure_day": "Friday"}, ["Route home to uni"]) == ["departure_day=Friday"]
