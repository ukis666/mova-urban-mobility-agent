"""MOVA environment check: Python, Ollama service, model presence and capabilities.

Exit code 0 when everything required is available, 1 otherwise. Prints actionable messages.
Usage:  .venv\\Scripts\\python.exe scripts\\check_environment.py
"""

from __future__ import annotations

import json
import os
import platform
import sys
import urllib.error
import urllib.request

OLLAMA_URL = os.environ.get("MOVA_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
MODEL = os.environ.get("MOVA_MODEL", "qwen3:4b-instruct")


def _get(path: str, payload: dict | None = None, timeout: float = 5.0) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        OLLAMA_URL + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def main() -> int:
    ok = True
    print(f"Python: {platform.python_version()} ({sys.executable})")
    if sys.version_info[:2] not in ((3, 11), (3, 12)):
        print("  [FAIL] Python 3.11 or 3.12 is required.")
        ok = False

    try:
        import mcp  # noqa: F401
        from importlib.metadata import version

        print(f"MCP SDK: {version('mcp')}")
    except Exception as exc:  # pragma: no cover - diagnostic path
        print(f"  [FAIL] MCP SDK not importable: {exc}. Run .\\scripts\\setup_windows.ps1")
        ok = False

    try:
        ver = _get("/api/version")["version"]
        print(f"Ollama: reachable at {OLLAMA_URL} (version {ver})")
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        print(f"  [FAIL] Ollama is not reachable at {OLLAMA_URL}: {exc}")
        print("         Start the Ollama desktop app, or run `ollama serve` in another terminal.")
        return 1

    tags = [m["name"] for m in _get("/api/tags").get("models", [])]
    if MODEL not in tags:
        print(f"  [FAIL] Model '{MODEL}' is not installed. Installed: {tags or 'none'}")
        print(f"         Install it with: ollama pull {MODEL}")
        return 1
    show = _get("/api/show", {"model": MODEL}, timeout=15)
    caps = show.get("capabilities", [])
    details = show.get("details", {})
    print(
        f"Model: {MODEL} ({details.get('parameter_size')}, {details.get('quantization_level')}), "
        f"capabilities: {', '.join(caps)}"
    )
    if "tools" not in caps:
        print("  [FAIL] The model does not report tool-calling capability.")
        ok = False
    print(f"Thinking mode used by MOVA: {os.environ.get('MOVA_THINK_MODE', 'off')} (see docs/DECISIONS.md D-004, D-012)")
    print("RESULT:", "OK" if ok else "PROBLEMS FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
