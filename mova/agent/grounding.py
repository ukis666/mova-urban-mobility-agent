"""Argument grounding guard: reject route constraints the user never stated.

Small local models tend to fill optional parameters with invented values (for example a budget
of 10 credits or a 18:00 deadline nobody asked for). Such a call is not executed; the model gets a
structured `ungrounded_constraint` observation and decides itself how to continue (usually by
repeating the call without the invented arguments). See docs/DECISIONS.md D-013.

The check is deliberately generous: a value counts as stated if its number (or an equivalent
unit/word form) appears anywhere in the user's messages of the conversation.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

CONSTRAINT_KEYS = ("max_fare_credits", "max_walking_m", "max_transfers", "arrive_by", "avoid_modes",
                   "departure_time", "departure_day")
_DAY_WORDS = {"monday": r"monday|pazartesi", "tuesday": r"tuesday|salı", "wednesday": r"wednesday|çarşamba",
              "thursday": r"thursday|perşembe", "friday": r"friday|cuma", "saturday": r"saturday|cumartesi",
              "sunday": r"sunday|pazar|weekend|hafta sonu"}

_WORD_NUMBERS = {"zero": 0, "no": 0, "one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5}
_ZERO_TRANSFER = re.compile(r"\b(no|avoid|without|zero|direct)\b[^.?!]{0,20}\b(transfer|change)|"
                            r"aktarma(sız|ma| yapma| istemiyorum| olmasın)|aktarmasız|direkt", re.I)
_MODE_WORDS = {"car": r"\bcar\b|driv|araba|araç|otomobil",
               "bus": r"\bbus|otobüs",
               "metro": r"metro|subway|underground|rail"}


def _numbers(text: str) -> set[float]:
    nums = {float(n.replace(",", ".")) for n in re.findall(r"-?\d+(?:[.,]\d+)?", text)}
    for word, value in _WORD_NUMBERS.items():
        if re.search(rf"\b{word}\b", text, re.I):
            nums.add(float(value))
    return nums


def ungrounded_constraints(args: dict[str, Any], user_texts: Iterable[str]) -> list[str]:
    """Return 'name=value' strings for constraint arguments not supported by the user's words."""
    text = "\n".join(t for t in user_texts if t)
    nums = _numbers(text)
    bad: list[str] = []
    for key in CONSTRAINT_KEYS:
        if key not in args or args[key] in (None, [], ""):
            continue
        value = args[key]
        ok = True
        if key in ("max_fare_credits", "max_walking_m"):
            try:
                v = float(value)
                ok = v in nums or (key == "max_walking_m" and v / 1000 in nums)
            except (TypeError, ValueError):
                ok = True  # malformed values are left to the tool's own validation
        elif key == "max_transfers":
            try:
                v = float(value)
                ok = v in nums or (v == 0 and bool(_ZERO_TRANSFER.search(text)))
            except (TypeError, ValueError):
                ok = True
        elif key == "departure_day":
            ok = bool(re.search(_DAY_WORDS.get(str(value).strip().lower(), re.escape(str(value))), text, re.I))
        elif key in ("arrive_by", "departure_time"):
            m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?", str(value))
            if m:
                h = int(m.group(1))
                ok = float(h) in nums or float(h - 12) in nums or float(h + 12) in nums
        elif key == "avoid_modes":
            modes = value if isinstance(value, list) else [value]
            ok = all(re.search(_MODE_WORDS.get(str(mo).lower(), re.escape(str(mo))), text, re.I) for mo in modes)
        if not ok:
            bad.append(f"{key}={value}")
    return bad
