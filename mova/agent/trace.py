"""MCP execution trace: a factual log of protocol calls (not model reasoning)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SECRET_KEYS = {"password", "token", "api_key", "apikey", "secret", "authorization"}


def redact(args: dict[str, Any]) -> dict[str, Any]:
    return {k: ("***" if k.lower() in SECRET_KEYS else v) for k, v in (args or {}).items()}


@dataclass
class TraceEvent:
    step: int
    kind: str                       # "discovery" | "tool_call" | "validation" (answer check, not MCP)
    tool: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    status: str = "ok"              # "ok" | "error" | "rejected"
    duration_ms: float = 0.0
    summary: str = ""
    result: Any = None              # structured tool result (for the dashboard's details view)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["duration_ms"] = round(self.duration_ms, 1)
        return d


def summarize_result(tool: str, data: Any) -> str:
    """One-line, human-readable summary of a structured tool result."""
    if not isinstance(data, dict):
        return str(data)[:160]
    if data.get("ok") is False:
        err = data.get("error") or {}
        return f"error {err.get('code', 'unknown')}: {str(err.get('message', ''))[:140]}"
    try:
        if tool == "resolve_location":
            st = data.get("status")
            if st == "resolved":
                loc = data["location"]
                return f"resolved '{data.get('query')}' -> {loc['location_id']} ({loc['name']})"
            if st == "ambiguous":
                return f"ambiguous '{data.get('query')}': " + ", ".join(c["location_id"] for c in data.get("candidates", []))
            return f"not_found '{data.get('query')}'"
        if tool == "calculate_route_options":
            opts = {o["route_id"]: o for o in data.get("options", [])}
            s = data.get("summary", {})
            f, c = opts.get(s.get("fastest_route_id")), opts.get(s.get("cheapest_route_id"))
            parts = [f"{len(opts)} options"]
            if f:
                parts.append(f"fastest {f['label']} {f['total_time_min']} min")
            if c:
                parts.append(f"cheapest {c['label']} {c['fare_credits']} cr")
            return "; ".join(parts)
        if tool == "compare_route_options":
            b = data.get("best_by", {})
            return f"compared {len(data.get('compared', []))} routes; best time {b.get('time')}, best fare {b.get('fare')}"
        if tool == "get_traffic_conditions":
            roads = data.get("roads", [])
            top = roads[0] if roads else None
            return f"{len(roads)} roads" + (f"; busiest {top['road']} ({top['traffic_level']}, x{top['travel_time_factor']})" if top else "")
        if tool == "check_route":
            why = "; ".join(data.get("reasons", [])[:2])
            return f"route {data.get('status')}" + (f": {why}" if why else "")
        if tool == "get_simulation_context":
            return f"{data.get('day')} {data.get('time')}, scenario {data.get('scenario_id')}, seed {data.get('seed')}"
    except (KeyError, TypeError):
        pass
    return "ok"
