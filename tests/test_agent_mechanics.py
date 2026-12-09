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


def test_answer_check_flags_only_unsupported_values():
    from mova.agent.answer_check import unsupported_values
    evidence = ['{"total_time_min": 20.04, "arrival_time": "08:35", "fare_credits": 3.75, "walking_distance_m": 6471}',
                "I only have 2.5 credits."]
    good = "Bus 1 + Metro: 20.0 min (arrive 08:35), 3.75 simulated credits; walking 6.5 km. Budget 2.5 credits."
    assert unsupported_values(good, evidence) == []
    assert unsupported_values("About 20 minutes and 3.8 cr.", evidence) == []          # usual roundings
    assert unsupported_values("25 dakika, 18:30'da varış, 12 simülasyon kredi", evidence) == \
        ["18:30", "25 dakika", "12 kredi"]


@with_mcp
async def test_unsupported_answer_gets_one_correction(mcp):
    llm = ScriptedLLM([
        LLMResponse(content="The metro takes 25 min and costs 12 credits."),     # invented numbers
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options",
                                                        {"origin_id": "loc_home", "destination_id": "loc_university"})]),
        LLMResponse(content="Take the metro."),
    ])
    r = await MovaAgent(llm, mcp).run("route home to uni")
    checks = [e for e in r.trace if e["kind"] == "validation"]
    assert [c["status"] for c in checks] == ["rejected", "ok"]
    assert r.reply == "Take the metro." and r.tool_calls == 1 and not r.grounding_warnings
    assert "not sent" in llm.seen_messages[1][-1]["content"]


@with_mcp
async def test_preference_variant_counts_as_duplicate(mcp):
    args = {"origin_id": "loc_home", "destination_id": "loc_university"}
    llm = ScriptedLLM([
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options", {**args, "preference": "cheapest"})]),
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options", {**args, "preference": "fastest"})]),
        LLMResponse(content="done"),
    ])
    r = await MovaAgent(llm, mcp).run("cheapest and fastest route home to uni")
    assert r.tool_calls == 1
    assert [e["status"] for e in r.trace if e["kind"] == "tool_call"] == ["ok", "rejected"]


def test_departure_time_needs_a_stated_departure_not_a_deadline():
    from mova.agent.grounding import ungrounded_constraints as ug
    deadline = ["I want to reach the university by 08:40 with at most 4 credits."]
    assert ug({"departure_time": "08:00"}, deadline) == ["departure_time=08:00"]
    assert ug({"departure_time": "08:40", "arrive_by": "08:40"}, deadline) == ["departure_time=08:40"]
    assert ug({"departure_time": "18:00"}, ["If I drive at 18:00 instead, how long?"]) == []
    assert ug({"departure_time": "18:30"}, ["Leaving at 6:30 pm, which route?"]) == []
    assert ug({"departure_time": "18:00"}, ["Saat 18:00'de çıkarsam ne kadar sürer?"]) == []
    assert ug({"departure_time": "09:00"}, ["I must be there before 9 am."]) == ["departure_time=09:00"]


@with_mcp
async def test_unstated_arguments_are_dropped_and_call_executed(mcp):
    args = {"origin_id": "loc_home", "destination_id": "loc_university"}
    llm = ScriptedLLM([
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options", {**args, "max_fare_credits": 10})]),
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options", {**args, "max_fare_credits": 10})]),
        LLMResponse(content="done"),
    ])
    r = await MovaAgent(llm, mcp).run("route home to uni")
    calls = [e for e in r.trace if e["kind"] == "tool_call"]
    assert calls[0]["status"] == "ok" and "max_fare_credits" not in calls[0]["arguments"]
    assert calls[0]["summary"].startswith("executed without unstated arguments max_fare_credits=10")
    assert calls[1]["status"] == "rejected" and r.tool_calls == 1               # repeat = duplicate
    tool_msg = [m for m in llm.seen_messages[1] if m["role"] == "tool"][-1]["content"]
    assert "dropped_unstated_arguments" in tool_msg


def test_answer_check_accepts_unit_and_locale_formats():
    from mova.agent.answer_check import unsupported_values
    ev = ['{"walking_distance_m": 6471}']
    assert unsupported_values("Walking 6.471 km, i.e. 6471 m.", ev) == []
    assert unsupported_values("Yürüyüş mesafesi: 6.471 metre", ev) == []


@pytest.mark.parametrize("text,expected", [
    ("I want to reach the university from home by 08:40 with at most 4 credits.", {"arrive_by": "08:40", "max_fare_credits": 4.0}),
    ("I only have 2.5 credits. How can I get there?", {"max_fare_credits": 2.5}),
    ("Walk at most 500 m and no transfers please", {"max_walking_m": 500.0, "max_transfers": 0}),
    ("En fazla 3 kredi harcayarak 9:30'a kadar hastaneye nasıl giderim?", {"max_fare_credits": 3.0, "arrive_by": "09:30"}),
    ("Aktarmasız, en fazla 1 km yürüyerek", {"max_transfers": 0, "max_walking_m": 1000.0}),
    ("How much does the metro cost?", {}),
    ("Is the car more than 4 credits?", {}),
])
def test_stated_constraints_extraction(text, expected):
    from mova.agent.grounding import stated_constraints
    assert stated_constraints(text) == expected


@with_mcp
async def test_missing_stated_constraint_is_added(mcp):
    llm = ScriptedLLM([
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options",
                                                        {"origin_id": "loc_home", "destination_id": "loc_university"})]),
        LLMResponse(content="done"),
    ])
    r = await MovaAgent(llm, mcp).run("Home to the university with at most 4 credits?")
    call = [e for e in r.trace if e["kind"] == "tool_call"][0]
    assert call["arguments"]["max_fare_credits"] == 4.0
    assert "added stated constraints max_fare_credits=4.0" in call["summary"]
    car = next(o for o in r.routes["options"] if o["modes"] == ["car"])
    assert car["satisfies_all_constraints"] is False


@with_mcp
async def test_blocked_route_triggers_one_replan_request(mcp):
    """Phase 5 (mocked model): check_route reports blocked -> answer without a new plan is sent back
    once with the replan arguments; the model then recalculates and the new plan is exposed."""
    rid = "rt:loc_home:loc_university:bus_metro"
    first = await MovaAgent(ScriptedLLM([
        LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options",
                                                        {"origin_id": "loc_home", "destination_id": "loc_university"})]),
        LLMResponse(content="Take Bus 1 and the metro."),
    ]), mcp).run("fastest route home to the university")
    assert first.routes
    await mcp.call_tool("control_simulation", {"action": "add_disruption", "kind": "line_suspension", "target": "B1"})
    try:
        llm = ScriptedLLM([
            LLMResponse(content="", tool_calls=[LLMToolCall("check_route", {"route_id": rid})]),
            LLMResponse(content="Your route is blocked. I will now compute new options."),
            LLMResponse(content="", tool_calls=[LLMToolCall("calculate_route_options",
                                                            {"origin_id": "loc_home", "destination_id": "loc_university"})]),
            LLMResponse(content="Line B1 is suspended; take the metro instead."),
        ])
        r = await MovaAgent(llm, mcp).run("Does my route still work?")
        kinds = [(e["tool"], e["status"]) for e in r.trace[1:]]
        assert ("replan_check", "rejected") in kinds
        assert [t for t, _ in kinds if t != "replan_check"] == ["check_route", "calculate_route_options"]
        assert "replan_with" in r.trace[1]["result"] and r.trace[1]["result"]["status"] == "blocked"
        assert "loc_university" in llm.seen_messages[2][-1]["content"]     # nudge carries the arguments
        assert r.reply.startswith("Line B1 is suspended")
        assert all(l.get("line") != "B1" for o in r.routes["options"] for l in o["legs"])
    finally:
        await mcp.call_tool("control_simulation", {"action": "clear_disruptions"})
