"""Defence-in-depth removal of model reasoning from assistant content.

MOVA never shows model reasoning. Ollama normally returns it in a separate `thinking` field,
which the adapter drops. If reasoning still leaks into `content` (e.g. `think:false` on a
thinking-only model), it is delimited by `</think>`; everything up to the last `</think>` is
removed, as are complete `<think>...</think>` blocks and stray tags.
"""

from __future__ import annotations

import re

_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CLOSE = re.compile(r"</think>", re.IGNORECASE)
_TAG = re.compile(r"</?think>", re.IGNORECASE)


def sanitize_content(text: str | None) -> tuple[str, bool]:
    """Return (clean_text, reasoning_was_removed)."""
    if not text:
        return "", False
    original = text
    text = _BLOCK.sub("", text)
    if _CLOSE.search(text):
        text = _CLOSE.split(text)[-1]
    if re.search(r"<think>", text, re.IGNORECASE):
        # An opened but never closed reasoning block: nothing after it can be trusted as an answer.
        text = re.split(r"<think>", text, flags=re.IGNORECASE)[0]
    text = _TAG.sub("", text).strip()
    return text, text != original.strip()
