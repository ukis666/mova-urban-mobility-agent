"""FastAPI backend for the MOVA dashboard.

One MCP client session (spawning the MOVA MCP server over stdio) and one agent live for the
lifetime of the app. Chat turns are serialised (the local model handles one request at a time).
Map geometry and simulation context are read through MCP resources; all user-facing tasks go
through the agent -> MCP path.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from mova.agent import MovaAgent
from mova.config import PACKAGE_DIR, get_settings
from mova.llm.ollama_client import OllamaChatClient
from mova.mcp_client import McpToolClient

STATIC_DIR = PACKAGE_DIR / "web" / "static"
MAX_HISTORY_MESSAGES = 12
log = logging.getLogger("mova.web")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class ResetRequest(BaseModel):
    session_id: str


class SimControlRequest(BaseModel):
    action: str = Field(pattern="^(status|play|pause|set_speed|advance|set_time|new_scenario|add_disruption|clear_disruptions)$")
    speed: int | None = None
    minutes: int | None = None
    day: str | None = None
    time: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    mode: str | None = None
    seed: int | None = None
    kind: str | None = None
    target: str | None = Field(default=None, max_length=80)
    factor: float | None = None


def task_state_from(routes: dict | None, previous: dict | None) -> dict | None:
    """Conversation task state: the current trip, its stated constraints and the latest route ids."""
    if not routes:
        return previous
    constraints: dict = {}
    for opt in routes.get("options", []):
        for k, c in (opt.get("constraints") or {}).items():
            constraints[k] = c.get("limit")
    s = routes.get("summary", {})
    return {
        "origin": routes["origin"], "destination": routes["destination"], "constraints": constraints,
        "route_ids": [o["route_id"] for o in routes.get("options", [])],
        "recommended_route_id": s.get("best_match_route_id") or s.get("fastest_valid_route_id") or s.get("fastest_route_id"),
        "departure": routes.get("simulation_time"), "revision": (routes.get("scenario") or {}).get("revision"),
    }


def revision_note(status: dict) -> str:
    return (f"[MOVA system note] The simulation state has changed since the earlier messages: it is now "
            f"{status['day']} {status['time']} ({status['period']}), scenario {status['scenario_id']}"
            + (f", active disruptions: {'; '.join(d['description'] for d in status['disruptions'])}" if status.get("disruptions") else "")
            + ". Route and traffic numbers given earlier in this conversation are outdated; call the tools "
            "again for any route or traffic question.")


def task_state_note(ts: dict | None) -> str | None:
    if not ts:
        return None
    cons = ", ".join(f"{k}={v}" for k, v in ts["constraints"].items()) or "none stated"
    return (f"[MOVA task state] Current trip: {ts['origin']['name']} ({ts['origin']['location_id']}) -> "
            f"{ts['destination']['name']} ({ts['destination']['location_id']}). Constraints: {cons}. "
            f"Routes calculated for departure {ts['departure']} (revision {ts['revision']}); route_ids: "
            f"{', '.join(ts['route_ids'])}; recommended {ts['recommended_route_id']}. If the new message names "
            "a different place (e.g. 'and to X?' / 'peki X'e?'), resolve X and use it as the new destination, "
            "keeping this origin and these constraints unless the user changes them.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    llm = OllamaChatClient(settings)
    mcp = McpToolClient()
    await mcp.start()
    app.state.settings = settings
    app.state.llm = llm
    app.state.mcp = mcp
    app.state.agent = MovaAgent(llm, mcp, max_steps=settings.max_steps)
    app.state.lock = asyncio.Lock()
    app.state.sessions: dict[str, list[dict]] = {}
    app.state.session_revisions: dict[str, str] = {}  # world revision at each session's last turn
    app.state.session_tasks: dict[str, dict] = {}     # conversation task state (trip, constraints, routes)
    app.state.session_routes: dict[str, dict] = {}    # last route result per session (restore on reload)
    health = await llm.health()
    app.state.warm_up_s = None
    warm_task = None
    if not health.get("reachable") or not health.get("model_installed"):
        log.warning("LLM not ready: %s", health.get("error"))
    else:
        async def _warm() -> None:  # load the model once so the first chat message is not a cold start
            app.state.warm_up_s = round(await llm.warm_up(), 2)
            log.info("Model warm-up finished in %ss", app.state.warm_up_s)
        warm_task = asyncio.create_task(_warm())
    try:
        yield
    finally:
        if warm_task is not None and not warm_task.done():
            warm_task.cancel()
        await mcp.close()
        await llm.aclose()


app = FastAPI(title="MOVA", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    info = await app.state.llm.health()
    mcp: McpToolClient = app.state.mcp
    try:
        specs = await mcp.list_tools()
        tools = [t.name for t in specs if not t.for_dashboard_only]
        dashboard_tools = [t.name for t in specs if t.for_dashboard_only]
        info["mcp"] = {"connected": True, "server": mcp.server_name, "protocol_version": mcp.protocol_version,
                       "tools": tools, "dashboard_tools": dashboard_tools}
    except Exception as exc:  # pragma: no cover - diagnostic path
        info["mcp"] = {"connected": False, "error": str(exc)}
    info["warm_up_s"] = app.state.warm_up_s
    info["num_ctx"] = app.state.settings.num_ctx
    info["ready"] = bool(info.get("reachable") and info.get("model_installed") and info["mcp"].get("connected"))
    return info


@app.get("/api/city")
async def city():
    return await app.state.mcp.read_resource_json("mova://city/map")


@app.get("/api/context")
async def context():
    return await app.state.mcp.read_resource_json("mova://simulation/context")


@app.get("/api/traffic")
async def traffic():
    return await app.state.mcp.read_resource_json("mova://traffic/current")


async def _sim(action: str, **kwargs) -> dict:
    args = {"action": action, **{k: v for k, v in kwargs.items() if v is not None}}
    outcome = await app.state.mcp.call_tool("control_simulation", args)
    if not outcome.ok:
        err = (outcome.data or {}).get("error", {}) if isinstance(outcome.data, dict) else {}
        raise HTTPException(status_code=400, detail=err.get("message", "Simulation control failed."))
    return outcome.data


@app.post("/api/sim")
async def sim_control(req: SimControlRequest):
    """Dashboard clock/scenario controls, executed by the MCP server (the single world authority)."""
    if app.state.lock.locked() and req.action != "status":
        raise HTTPException(status_code=409, detail="Clock controls are locked while MOVA is planning a request.")
    return await _sim(**req.model_dump())


@app.post("/api/chat")
async def chat(req: ChatRequest):
    session_id = req.session_id or uuid.uuid4().hex
    sessions: dict[str, list[dict]] = app.state.sessions
    history = sessions.setdefault(session_id, [])
    if app.state.lock.locked():
        raise HTTPException(status_code=429, detail="MOVA is still answering the previous message. Please wait.")
    async with app.state.lock:
        # Hold the clock during the turn so every tool call of one request sees the same world
        # state (one revision); resume afterwards (D-017).
        status = await _sim("status")
        held = bool(status.get("running"))
        if held:
            await _sim("pause")
        # If the world changed since this conversation's previous turn, tell the model that earlier
        # numbers in the history are outdated (prevents answering from stale history).
        note = None
        last_rev = app.state.session_revisions.get(session_id)
        if history and last_rev and last_rev != status["revision"]:
            note = revision_note(status)
        app.state.session_revisions[session_id] = status["revision"]
        task_note = task_state_note(app.state.session_tasks.get(session_id)) if history else None
        context = "\n".join(n for n in (task_note, note) if n) or None
        try:
            result = await app.state.agent.run(req.message.strip(), history, context_note=context,
                                               task_state=app.state.session_tasks.get(session_id))
        finally:
            if held:
                await _sim("play")
    # Only user text and final answers are kept as conversation memory (never reasoning).
    history += [{"role": "user", "content": req.message.strip()}, {"role": "assistant", "content": result.reply}]
    del history[:-MAX_HISTORY_MESSAGES]
    app.state.session_tasks[session_id] = task_state_from(result.routes, app.state.session_tasks.get(session_id))
    if result.routes:
        app.state.session_routes[session_id] = result.routes
    return {"task_state": app.state.session_tasks.get(session_id), "session_id": session_id, "clock_held": held, "revision_note": note is not None, **result.to_dict()}


@app.post("/api/reset")
async def reset(req: ResetRequest):
    for store in (app.state.sessions, app.state.session_revisions, app.state.session_tasks, app.state.session_routes):
        store.pop(req.session_id, None)
    return {"ok": True}


@app.get("/api/session")
async def session_state(session_id: str):
    """Conversation restore after a page reload: messages, last routes and task state."""
    return {"session_id": session_id, "messages": app.state.sessions.get(session_id, []),
            "routes": app.state.session_routes.get(session_id),
            "task_state": app.state.session_tasks.get(session_id)}
