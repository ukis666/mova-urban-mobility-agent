"""Answer grounding check (brief §13.6): critical numbers in a final answer must come from evidence.

Checked values: clock times (HH:MM) and numbers attached to a duration, money or distance unit
(minutes, credits, km, metres; English and Turkish). A value is supported if it appears in the
turn's evidence (MCP tool results, the user's messages, earlier answers of the conversation),
allowing the usual roundings (1 decimal, whole number, metres shown as km). The agent uses the
result for one bounded correction attempt; it never selects tools itself.
"""

from __future__ import annotations

import re
from typing import Iterable

_NUM = r"(\d+(?:[.,]\d+)?)"
_FILLER = r"(?:\s*(?:simulated|simülasyon|simüle|sim\.)\s*)?"
_UNITS = (r"min(?:ute)?s?|mins|dk|dakika|credits?|cr|kredi|krediye|km|kilomet(?:re|er)s?|"
          r"m\b|metres?|meters?|metre")
_VALUE_RE = re.compile(rf"{_NUM}\s*{_FILLER}\s*({_UNITS})", re.IGNORECASE)
_TIME_RE = re.compile(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b")
_EVIDENCE_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _to_float(text: str) -> float:
    return float(text.replace(",", "."))


def _evidence_numbers(evidence: Iterable[str]) -> tuple[set[float], set[str]]:
    nums: set[float] = set()
    times: set[str] = set()
    for text in evidence:
        if not text:
            continue
        for h, m in _TIME_RE.findall(text):
            times.add(f"{int(h):02d}:{m}")
        for n in _EVIDENCE_NUM_RE.findall(text.replace(",", ".")):
            e = float(n)
            nums.update({e, round(e, 1), round(e), round(e / 1000, 1), round(e / 1000, 2), round(e / 1000, 3)})
    return nums, times


def unsupported_values(reply: str, evidence: Iterable[str]) -> list[str]:
    """Return the values in `reply` that no evidence supports (empty list = grounded)."""
    nums, times = _evidence_numbers(evidence)
    bad: list[str] = []
    for h, m in _TIME_RE.findall(reply):
        t = f"{int(h):02d}:{m}"
        if t not in times and t not in bad:
            bad.append(t)
    for n, unit in _VALUE_RE.findall(reply):
        candidates = [_to_float(n)]
        if re.fullmatch(r"\d{1,3}[.,]\d{3}", n):  # "6.471 metre": thousands separator (Turkish style)
            candidates.append(float(n.replace(".", "").replace(",", "")))
        if not any(abs(v - e) < 1e-6 for v in candidates for e in nums):
            label = f"{n} {unit}"
            if label not in bad:
                bad.append(label)
    return bad
