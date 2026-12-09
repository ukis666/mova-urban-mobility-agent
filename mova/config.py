"""Runtime settings, read from environment variables with safe defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
DATA_DIR = PACKAGE_DIR / "data"


def _int_or_none(value: str | None) -> int | None:
    if value is None or value.strip() == "":
        return None
    return int(value)


@dataclass(frozen=True)
class Settings:
    ollama_url: str = field(default_factory=lambda: os.environ.get("MOVA_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"))
    model: str = field(default_factory=lambda: os.environ.get("MOVA_MODEL", "qwen3:4b-instruct"))
    # "off": send think=false (default; qwen3:4b-instruct is a non-thinking model, D-012).
    # "hidden": send think=true and discard the `thinking` field (only for the thinking model qwen3:4b).
    think_mode: str = field(default_factory=lambda: os.environ.get("MOVA_THINK_MODE", "off").strip().lower())
    num_ctx: int = field(default_factory=lambda: int(os.environ.get("MOVA_NUM_CTX", "8192")))
    num_predict: int = field(default_factory=lambda: int(os.environ.get("MOVA_NUM_PREDICT", "1024")))
    temperature: float = field(default_factory=lambda: float(os.environ.get("MOVA_TEMPERATURE", "0.2")))
    llm_seed: int | None = field(default_factory=lambda: _int_or_none(os.environ.get("MOVA_LLM_SEED")))
    # How long Ollama keeps the model loaded after a request (avoids reloads between messages).
    keep_alive: str = field(default_factory=lambda: os.environ.get("MOVA_KEEP_ALIVE", "30m"))
    llm_timeout_s: float = field(default_factory=lambda: float(os.environ.get("MOVA_LLM_TIMEOUT_S", "180")))
    max_steps: int = field(default_factory=lambda: int(os.environ.get("MOVA_MAX_STEPS", "6")))
    web_host: str = field(default_factory=lambda: os.environ.get("MOVA_HOST", "127.0.0.1"))
    web_port: int = field(default_factory=lambda: int(os.environ.get("MOVA_PORT", "8765")))

    def __post_init__(self) -> None:
        if self.think_mode not in {"hidden", "off"}:
            raise ValueError("MOVA_THINK_MODE must be 'hidden' or 'off'")


def get_settings() -> Settings:
    return Settings()
