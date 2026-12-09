"""Build deliverables/source/MOVA_Source.zip from the committed tree (git archive) and audit it.

Only files tracked by git at HEAD are packaged, so virtual environments, caches, runtime state,
logs, model weights and any untracked local files can never enter the ZIP. The audit fails if a
forbidden path or a machine-specific path appears anyway.

Usage:  .venv\\Scripts\\python.exe scripts\\package_source.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables" / "source" / "MOVA_Source.zip"
PREFIX = "MOVA/"
# Development working notes stay in the repository, not in the submission (brief section 9).
EXCLUDE = [":(exclude)deliverables", ":(exclude).claude", ":(exclude)MOVA_PROJECT_BRIEF.md",
           ":(exclude)AGENTS.md", ":(exclude)CLAUDE.md", ":(exclude)docs/project_state"]
FORBIDDEN_PATHS = re.compile(r"(^|/)(\.venv|venv|__pycache__|\.pytest_cache|runtime|logs|models)(/|$)|"
                             r"\.(gguf|safetensors|bin|pyc|log|env|key|pem)$", re.I)
MACHINE_PATH = re.compile(r"[A-Za-z]:\\\\?Users\\\\?[^\\\s\"']+|/home/[a-z]+/|/Users/[A-Za-z]+/")
REQUIRED = ["README.md", "CONTRIBUTORS.md", "requirements.txt", "pyproject.toml", "run_mova.bat", "stop_mova.bat",
            "scripts/setup_windows.ps1", "scripts/check_environment.py", "mova/mcp_server/server.py",
            "mova/mcp_client/client.py", "mova/agent/agent.py", "mova/data/city.json"]


def main() -> int:
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.strip()
    if dirty:
        print("Uncommitted changes to tracked files - commit first so the ZIP matches the tested commit:\n" + dirty)
        return 1
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "archive", "--format=zip", f"--prefix={PREFIX}", "-o", str(OUT), "HEAD", "--", ".",
                    *EXCLUDE], cwd=ROOT, check=True)
    problems: list[str] = []
    with zipfile.ZipFile(OUT) as zf:
        names = [n[len(PREFIX):] for n in zf.namelist() if n.startswith(PREFIX)]
        for n in names:
            if FORBIDDEN_PATHS.search(n):
                problems.append(f"forbidden path: {n}")
        for req in REQUIRED:
            if req not in names:
                problems.append(f"missing required file: {req}")
        for n in names:
            if n.endswith((".py", ".md", ".json", ".txt", ".bat", ".ps1", ".toml", ".js", ".html", ".css")):
                text = zf.read(PREFIX + n).decode("utf-8", errors="replace")
                m = MACHINE_PATH.search(text)
                if m:
                    problems.append(f"machine-specific path in {n}: {m.group(0)[:60]}")
    size_kb = OUT.stat().st_size / 1024
    print(f"{OUT.relative_to(ROOT)}: commit {head}, {len(names)} entries, {size_kb:.0f} KiB")
    for p in problems:
        print("  PROBLEM", p)
    print("Audit: " + ("FAILED" if problems else "passed (no venv, caches, runtime state, weights, secrets or machine paths)"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
