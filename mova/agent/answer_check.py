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
# On-time probabilities are never produced by the engine (brief section 13.6: no unsupported
# on-time probabilities); such claims are always flagged.
_PROBABILITY_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%\s*(?:chance|probability|likely|likelihood|sure|certain|olasılık|ihtimal)|"
                             r"(?:%|yüzde)\s*(\d+)\s*(?:olasılık|ihtimal)", re.I)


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
    for m in _PROBABILITY_RE.finditer(reply):
        bad.append(f"probability claim '{m.group(0).strip()}'")
    for n, unit in _VALUE_RE.findall(reply):
        candidates = [_to_float(n)]
        if re.fullmatch(r"\d{1,3}[.,]\d{3}", n):  # "6.471 metre": thousands separator (Turkish style)
            candidates.append(float(n.replace(".", "").replace(",", "")))
        if not any(abs(v - e) < 1e-6 for v in candidates for e in nums):
            label = f"{n} {unit}"
            if label not in bad:
                bad.append(label)
    return bad


# Claims checked against the structured observations (brief section 13.6: structured validation).
_ONLY_OPTION_RE = re.compile(r"\b(only (viable|possible|available|feasible|valid) (option|route|choice)|"
                             r"no other (route|option)s?( fits| meets| is| are| within)?|"
                             r"the only (option|route|way))\b|tek (uygun |geçerli )?(seçenek|yol)", re.I)
_UNKNOWN_PLACE_RE = re.compile(r"\b(no such (location|place)|(does not|doesn't|did not) exist|not (a )?(known|valid) "
                               r"(location|place)|could(n't| not) find|unknown (location|place|destination))\b|"
                               r"bulunamadı|böyle bir (yer|konum)|mevcut değil", re.I)


def unsupported_claims(reply: str, routes: dict | None, resolve_statuses: list[str]) -> list[str]:
    """Claims that contradict, or are not backed by, this turn's tool results."""
    bad: list[str] = []
    if routes and _ONLY_OPTION_RE.search(reply or ""):
        n = (routes.get("summary") or {}).get("feasible_option_count")
        if n is None:
            n = len(routes.get("options", []))
        if n and n > 1:
            bad.append(f"'only option' claim, but {n} options meet the constraints")
    if _UNKNOWN_PLACE_RE.search(reply or "") and not any(s in ("not_found", "ambiguous") for s in resolve_statuses):
        bad.append("place declared unknown without a resolve_location check")
    return bad + category_claim_errors(reply, routes)


_CATEGORY_RE = re.compile(r"\b(fastest|quickest|cheapest|most reliable|least walking|fewest transfers)\b", re.I)
_CATEGORY_KEYS = {"fastest": "fastest", "quickest": "fastest", "cheapest": "cheapest",
                  "most reliable": "most_reliable", "least walking": "least_walking",
                  "fewest transfers": "fewest_transfers"}


def category_claim_errors(reply: str, routes: dict | None) -> list[str]:
    """'<option> is the fastest / cheapest / most reliable ...' must match the route summary.

    A claim is accepted when the named option holds that category among all options, among the
    options meeting the constraints, or (for cheapest) among motorised or public-transport options.
    Only the text right after an option label is attributed to it (English answers)."""
    if not routes or not reply:
        return []
    opts = routes.get("options", [])
    s = routes.get("summary") or {}
    labels = sorted({o["label"] for o in opts}, key=len, reverse=True)
    if not labels:
        return []
    label_re = re.compile(r"(?<![\w+])(" + "|".join(re.escape(lb) for lb in labels) + r")(?!\s*\+)", re.I)
    hits = list(label_re.finditer(reply))
    by_label = {}
    for o in opts:
        by_label.setdefault(o["label"].lower(), set()).add(o["route_id"])
    bad: list[str] = []
    for i, m in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(reply)
        window = reply[m.end():min(end, m.end() + 70)]
        window = re.split(r"(?<!\d)\.|\.(?!\d)|[;\n]", window)[0]   # sentence end, not a decimal point
        for c in _CATEGORY_RE.findall(window):
            key = _CATEGORY_KEYS[c.lower()]
            holders = {s.get(f"{key}_route_id"), s.get(f"{key}_valid_route_id")}
            if key == "cheapest":
                holders |= {s.get("cheapest_motorised_route_id"), s.get("cheapest_motorised_valid_route_id"),
                            s.get("cheapest_transit_route_id")}
            if not (by_label.get(m.group(1).lower(), set()) & holders):
                bad.append(f"'{m.group(1)}' called {c.lower()}, which the route results do not support")
    return list(dict.fromkeys(bad))
