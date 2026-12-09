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
        tools = [t.name for t in await mcp.list_tools()]
        info["mcp"] = {"connected": True, "server": mcp.server_name, "protocol_version": mcp.protocol_version,
                       "tools": tools}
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


@app.post("/api/chat")
async def chat(req: ChatRequest):
    session_id = req.session_id or uuid.uuid4().hex
    sessions: dict[str, list[dict]] = app.state.sessions
    history = sessions.setdefault(session_id, [])
    if app.state.lock.locked():
        raise HTTPException(status_code=429, detail="MOVA is still answering the previous message. Please wait.")
    async with app.state.lock:
        result = await app.state.agent.run(req.message.strip(), history)
    # Only user text and final answers are kept as conversation memory (never reasoning).
    history += [{"role": "user", "content": req.message.strip()}, {"role": "assistant", "content": result.reply}]
    del history[:-MAX_HISTORY_MESSAGES]
    return {"session_id": session_id, **result.to_dict()}


@app.post("/api/reset")
async def reset(req: ResetRequest):
    app.state.sessions.pop(req.session_id, None)
    return {"ok": True}
