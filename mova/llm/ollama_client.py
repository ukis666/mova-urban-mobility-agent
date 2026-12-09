"""Ollama chat adapter for the local Qwen3-4B model.

Thinking policy (docs/DECISIONS.md D-004): the `thinking` field of every response is dropped
here and never returned, logged or stored. Content is passed through `sanitize_content`.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from mova.config import Settings
from mova.llm.sanitize import sanitize_content


class LLMUnavailableError(RuntimeError):
    """Raised when Ollama is not reachable or the model is missing."""


@dataclass
class LLMToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str                                  # sanitised final text (may be empty)
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    reasoning_removed_from_content: bool = False  # True if the sanitiser had to strip leaked reasoning
    done_reason: str | None = None
    prompt_tokens: int = 0
    output_tokens: int = 0                        # includes hidden reasoning tokens
    duration_s: float = 0.0
    # Ollama-reported timings (seconds); used for benchmarks only.
    load_s: float = 0.0
    prompt_eval_s: float = 0.0
    eval_s: float = 0.0


class OllamaChatClient:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._client = client or httpx.AsyncClient(base_url=settings.ollama_url, timeout=settings.llm_timeout_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def health(self) -> dict[str, Any]:
        """Check Ollama reachability and model presence. Never raises."""
        info: dict[str, Any] = {"ollama_url": self.settings.ollama_url, "model": self.settings.model,
                                "think_mode": self.settings.think_mode}
        try:
            v = await self._client.get("/api/version", timeout=5)
            info["ollama_version"] = v.json().get("version")
            tags = await self._client.get("/api/tags", timeout=5)
            names = [m["name"] for m in tags.json().get("models", [])]
            info["model_installed"] = self.settings.model in names
            info["reachable"] = True
            if not info["model_installed"]:
                info["error"] = f"Model '{self.settings.model}' is not installed. Run: ollama pull {self.settings.model}"
        except (httpx.HTTPError, OSError, ValueError) as exc:
            info["reachable"] = False
            info["model_installed"] = False
            info["error"] = (f"Ollama is not reachable at {self.settings.ollama_url} ({exc.__class__.__name__}). "
                             "Start the Ollama app or run `ollama serve`.")
        return info

    def _payload(self, messages: list[dict], tools: list[dict] | None) -> dict[str, Any]:
        options: dict[str, Any] = {
            "temperature": self.settings.temperature,
            "top_p": 0.95,
            "top_k": 20,
            "num_ctx": self.settings.num_ctx,
            "num_predict": self.settings.num_predict,
        }
        if self.settings.llm_seed is not None:
            options["seed"] = self.settings.llm_seed
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "stream": False,
            # "hidden": reasoning is routed to the `thinking` field, which we drop below.
            "think": self.settings.think_mode == "hidden",
            "options": options,
            "keep_alive": self.settings.keep_alive,
        }
        if tools:
            payload["tools"] = tools
        return payload

    async def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        start = time.perf_counter()
        try:
            resp = await self._client.post("/api/chat", json=self._payload(messages, tools))
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise LLMUnavailableError(
                f"Ollama is not reachable at {self.settings.ollama_url}. Start the Ollama app or run `ollama serve`."
            ) from exc
        if resp.status_code == 404:
            raise LLMUnavailableError(f"Model '{self.settings.model}' not found in Ollama: {resp.text[:200]}")
        resp.raise_for_status()
        body = resp.json()
        message = dict(body.get("message") or {})
        message.pop("thinking", None)  # THINKING POLICY: discard immediately, never propagate.
        content, removed = sanitize_content(message.get("content"))
        calls: list[LLMToolCall] = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"_unparsed": args}
            calls.append(LLMToolCall(name=str(fn.get("name", "")), arguments=args if isinstance(args, dict) else {}))
        return LLMResponse(
            content=content,
            tool_calls=calls,
            reasoning_removed_from_content=removed,
            done_reason=body.get("done_reason"),
            prompt_tokens=int(body.get("prompt_eval_count") or 0),
            output_tokens=int(body.get("eval_count") or 0),
            duration_s=time.perf_counter() - start,
            load_s=_ns(body.get("load_duration")),
            prompt_eval_s=_ns(body.get("prompt_eval_duration")),
            eval_s=_ns(body.get("eval_duration")),
        )

    async def warm_up(self) -> float:
        """Load the model into memory (empty request) so the first user message is not a cold start."""
        start = time.perf_counter()
        try:
            await self._client.post("/api/chat", json={"model": self.settings.model, "messages": [],
                                                        "keep_alive": self.settings.keep_alive,
                                                        "options": {"num_ctx": self.settings.num_ctx}})
        except httpx.HTTPError:
            pass
        return time.perf_counter() - start


def _ns(value) -> float:
    return round(int(value or 0) / 1e9, 3)


def _simplify_property(prop: dict) -> dict:
    """Collapse `anyOf: [T, null]` + `default: null` (optional parameters) into plain `T`.

    Optionality is already expressed by the property not being in `required`; the explicit null
    branch and default make small models fill optional constraints with invented values.
    """
    prop = {k: v for k, v in prop.items() if k not in ("title", "default")}
    variants = prop.get("anyOf")
    if isinstance(variants, list):
        non_null = [v for v in variants if v.get("type") != "null"]
        if len(non_null) == 1:
            prop.pop("anyOf")
            prop = {**non_null[0], **prop}
    return prop


def tool_specs_to_ollama(specs) -> list[dict]:
    """Convert MCP tool specs (discovered at runtime) into Ollama's function-tool format."""
    tools = []
    for s in specs:
        schema = dict(s.input_schema)
        schema.pop("title", None)
        schema["properties"] = {k: _simplify_property(v) for k, v in (schema.get("properties") or {}).items()}
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        tools.append({"type": "function", "function": {"name": s.name, "description": s.description, "parameters": schema}})
    return tools
