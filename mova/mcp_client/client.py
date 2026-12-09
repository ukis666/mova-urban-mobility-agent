"""MCP client: spawns the MOVA MCP server and talks to it over the MCP protocol (stdio).

Only this module touches the MCP SDK on the client side. The agent sees tools exclusively
through `list_tools()` (runtime discovery) and `call_tool()` (tools/call requests).
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from mcp import ClientSession, StdioServerParameters, stdio_client

from mova.config import PROJECT_ROOT


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def for_dashboard_only(self) -> bool:
        return self.meta.get("audience") == "dashboard"


@dataclass
class ToolCallOutcome:
    name: str
    arguments: dict[str, Any]
    ok: bool                      # False on protocol error, MCP isError, or tool result ok=false
    data: Any                     # parsed JSON result (or {"error": ...})
    is_protocol_error: bool = False
    duration_ms: float = 0.0
    raw_text: str = field(default="", repr=False)


def default_server_parameters() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "mova.mcp_server"],
        cwd=str(PROJECT_ROOT),
        # MOVA_* settings (simulation mode, home location, ...) are passed through to the server.
        env={"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
             **{k: v for k, v in os.environ.items() if k.startswith("MOVA_")}},
    )


class McpToolClient:
    """Async context manager owning one MCP client session to the MOVA server."""

    def __init__(self, server: StdioServerParameters | None = None):
        self._server = server or default_server_parameters()
        self._stack: AsyncExitStack | None = None
        self.session: ClientSession | None = None
        self.server_name: str | None = None
        self.server_version: str | None = None
        self.protocol_version: str | None = None

    async def __aenter__(self) -> "McpToolClient":
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def start(self) -> None:
        self._stack = AsyncExitStack()
        read, write = await self._stack.enter_async_context(stdio_client(self._server))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        init = await self.session.initialize()
        info = getattr(init, "server_info", None) or getattr(init, "serverInfo", None)
        self.server_name = getattr(info, "name", None)
        self.server_version = getattr(info, "version", None)
        self.protocol_version = getattr(init, "protocol_version", None) or getattr(init, "protocolVersion", None)

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self.session = None

    def _require(self) -> ClientSession:
        if self.session is None:
            raise RuntimeError("MCP client session is not started")
        return self.session

    async def list_tools(self) -> list[ToolSpec]:
        """Runtime tool discovery via the MCP `tools/list` request."""
        result = await self._require().list_tools()
        specs = []
        for t in result.tools:
            schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}
            meta = getattr(t, "meta", None) or getattr(t, "_meta", None) or {}
            specs.append(ToolSpec(name=t.name, description=t.description or "", input_schema=dict(schema),
                                  meta=dict(meta)))
        return specs

    async def call_tool(self, name: str, arguments: dict[str, Any] | None) -> ToolCallOutcome:
        """Invoke a tool via the MCP `tools/call` request and parse its structured JSON result."""
        args = dict(arguments or {})
        start = time.perf_counter()
        try:
            result = await self._require().call_tool(name, args)
        except Exception as exc:  # protocol/transport failure
            return ToolCallOutcome(name, args, ok=False,
                                   data={"ok": False, "error": {"code": "mcp_protocol_error", "message": str(exc)}},
                                   is_protocol_error=True, duration_ms=(time.perf_counter() - start) * 1000)
        duration = (time.perf_counter() - start) * 1000
        text = "\n".join(getattr(c, "text", "") for c in result.content if getattr(c, "type", "") == "text")
        structured = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
        if structured is not None:
            data = structured.get("result", structured) if isinstance(structured, dict) and set(structured) == {"result"} else structured
        else:
            try:
                data = json.loads(text)
            except (json.JSONDecodeError, TypeError):
                data = {"ok": False, "error": {"code": "tool_error", "message": text.strip()[:2000]}} if result.is_error else {"text": text}
        if result.is_error and not (isinstance(data, dict) and data.get("ok") is False):
            data = {"ok": False, "error": {"code": "tool_error", "message": text.strip()[:2000]}}
        ok = (not result.is_error) and not (isinstance(data, dict) and data.get("ok") is False)
        return ToolCallOutcome(name, args, ok=ok, data=data, duration_ms=duration, raw_text=text)

    async def read_resource_json(self, uri: str) -> Any:
        result = await self._require().read_resource(uri)
        for c in result.contents:
            text = getattr(c, "text", None)
            if text is not None:
                return json.loads(text)
        raise ValueError(f"Resource {uri} returned no text content")
