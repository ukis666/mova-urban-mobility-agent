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
                   "departure_time", "departure_day", "preference")
_PREFERENCE_WORDS = {
    "fastest": r"fast|quick|soon|hurry|hızlı|çabuk|acele|en kısa",
    "cheapest": r"cheap|budget|inexpensive|save money|low cost|ucuz|ekonomik|uygun fiyat",
    "cheapest_motorised": r"cheap|ucuz",
    "most_reliable": r"reliab|predictab|on time|punctual|güvenilir|dakik|zamanında",
    "fewest_transfers": r"transfer|change|direct|aktarma|direkt",
    "least_walking": r"walk|yürü",
    "least_traffic": r"traffic|congest|trafik",
}
_DAY_WORDS = {"monday": r"monday|pazartesi", "tuesday": r"tuesday|salı", "wednesday": r"wednesday|çarşamba",
              "thursday": r"thursday|perşembe", "friday": r"friday|cuma", "saturday": r"saturday|cumartesi",
              "sunday": r"sunday|pazar\b|weekend|hafta sonu"}

_WORD_NUMBERS = {"zero": 0, "no": 0, "one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5}
_ZERO_TRANSFER = re.compile(r"\b(no|avoid|without|zero|direct)\b[^.?!]{0,20}\b(transfer|change)|"
                            r"aktarma(sız|ma| yapma| istemiyorum| olmasın)|aktarmasız|direkt", re.I)
_MODE_WORDS = {"car": r"\bcar\b|driv|araba|araç|otomobil",
               "bus": r"\bbus|otobüs",
               "metro": r"metro|subway|underground|rail"}


_TIME_MENTION = re.compile(r"\b([01]?\d|2[0-3])(?:[:.]([0-5]\d))?\s*(am|pm|a\.m\.|p\.m\.)?", re.I)
_DEPART_BEFORE = re.compile(r"(leav\w*|depart\w*|start\w*|set(?:ting)? off|go(?:ing)?|driv\w*|\bat|from|saat)\s*$", re.I)
_DEPART_AFTER = re.compile(r"^\s*(?:'?(?:de|da|te|ta))?\s*(çık|hareket|yola|kalk|gidersem|gitsem|başla)", re.I)
_ARRIVE_BEFORE = re.compile(r"(by|before|until|arriv\w*|reach\w*|be there)\s*(?:at\s*)?$", re.I)


def _departure_times(text: str) -> set[int]:
    """Minutes of day the user mentioned as a departure time (not as a deadline)."""
    out: set[int] = set()
    for m in _TIME_MENTION.finditer(text):
        if not m.group(2) and not m.group(3):
            before_txt = text[max(0, m.start() - 8):m.start()].lower()
            if "saat" not in before_txt and " at " not in f" {before_txt}":
                continue  # a bare number is not a time
        h = int(m.group(1)) % 24
        ap = (m.group(3) or "").lower()
        if ap.startswith("p") and h < 12:
            h += 12
        if ap.startswith("a") and h == 12:
            h = 0
        before = text[max(0, m.start() - 25):m.start()]
        after = text[m.end():m.end() + 25]
        if _ARRIVE_BEFORE.search(before):
            continue
        if _DEPART_BEFORE.search(before) or _DEPART_AFTER.search(after):
            out.add(h * 60 + int(m.group(2) or 0))
    return out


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
        elif key == "preference":
            ok = bool(re.search(_PREFERENCE_WORDS.get(str(value), r"(?!x)x"), text, re.I))
        elif key == "departure_day":
            ok = bool(re.search(_DAY_WORDS.get(str(value).strip().lower(), re.escape(str(value))), text, re.I))
        elif key == "departure_time":
            m = re.match(r"^\s*(\d{1,2}):(\d{2})", str(value))
            if m:
                v = int(m.group(1)) * 60 + int(m.group(2))
                ok = v in _departure_times(text) and str(value) != str(args.get("arrive_by"))
        elif key == "arrive_by":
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


# ---- stated constraints the model left out (argument completion, D-020) ----------------------

_N = r"(\d+(?:[.,]\d+)?)"
_BUDGET_PATTERNS = [
    re.compile(rf"(?:at most|max(?:imum)?|up to|no more than|not more than|under|less than|only have|i have|"
               rf"budget(?: of| is)?|within)\s*(?:a budget of\s*)?{_N}\s*(?:simulated\s*)?(?:credits?|cr\b)", re.I),
    re.compile(rf"(?:en fazla|en çok|bütçem|bütçe(?:m)? ?:?|sadece|yalnızca|elimde)\s*{_N}\s*(?:simülasyon\s*)?kredi", re.I),
    re.compile(rf"{_N}\s*(?:simülasyon\s*)?kredi(?:m var|lik bütçe|yi geçmesin|den fazla olmasın|dan fazla olmasın)", re.I),
]
_DEADLINE_PATTERNS = [
    re.compile(r"(?:\bby|before|no later than|until|arrive (?:at|by))\s*(\d{1,2})[:.](\d{2})", re.I),
    re.compile(r"(\d{1,2})[:.](\d{2})\s*'?(?:e|a|ye|ya|'e|'a)?\s*kadar", re.I),
]
_WALK_PATTERNS = [
    re.compile(rf"walk(?:ing)?\s*(?:at most|max(?:imum)?|no more than|up to|less than)\s*{_N}\s*(km|m\b|metres?|meters?)", re.I),
    re.compile(rf"(?:at most|max(?:imum)?|no more than|up to|less than)\s*{_N}\s*(km|m\b|metres?|meters?)\s*(?:of\s*)?walk", re.I),
    re.compile(rf"en (?:fazla|çok)\s*{_N}\s*(km|metre|m\b)\s*yürü", re.I),
]
_TRANSFERS_MAX = re.compile(r"(?:at most|max(?:imum)?|no more than)\s*(\d)\s*(?:transfers?|changes?)|en fazla\s*(\d)\s*aktarma", re.I)


def stated_constraints(text: str) -> dict[str, Any]:
    """Hard constraints the user stated explicitly in `text` (conservative patterns only)."""
    out: dict[str, Any] = {}
    for p in _BUDGET_PATTERNS:
        m = p.search(text)
        if m:
            out["max_fare_credits"] = float(m.group(1).replace(",", "."))
            break
    for p in _DEADLINE_PATTERNS:
        m = p.search(text)
        if m and int(m.group(1)) < 24:
            out["arrive_by"] = f"{int(m.group(1)):02d}:{m.group(2)}"
            break
    for p in _WALK_PATTERNS:
        m = p.search(text)
        if m:
            v = float(m.group(1).replace(",", "."))
            out["max_walking_m"] = v * 1000 if m.group(2).lower() == "km" else v
            break
    m = _TRANSFERS_MAX.search(text)
    if m:
        out["max_transfers"] = int(m.group(1) or m.group(2))
    elif re.search(r"\b(no|without|zero)\s+(transfers?|changes?)\b|aktarmasız|aktarma (yapmadan|olmadan|istemiyorum)", text, re.I):
        out["max_transfers"] = 0
    return out


_CLEAR = {
    "max_fare_credits": re.compile(r"(no|without|forget|ignore|drop|remove)\s+(the\s+|my\s+|a\s+)?(budget|price limit|cost limit)|bütçe(\s+sınırı)?\s*(yok|önemli değil|olmasın)", re.I),
    "max_walking_m": re.compile(r"(no|without|forget|ignore)\s+(the\s+|a\s+)?walking limit|yürüme sınırı\s*(yok|olmasın)", re.I),
    "max_transfers": re.compile(r"transfers?\s+(are|is)\s+(ok|fine|allowed)|(forget|ignore)\s+(the\s+)?transfer limit|aktarma\s+(olabilir|sorun değil)", re.I),
}
PERSISTENT = ("max_fare_credits", "max_walking_m", "max_transfers")


def conversation_constraints(user_texts: list[str]) -> dict[str, Any]:
    """Hard constraints in force for the latest message: budget, walking and transfer limits stated
    earlier in the conversation persist (later statements override, explicit removals clear them);
    a deadline applies only when stated in the latest message (deadlines are trip-specific)."""
    out: dict[str, Any] = {}
    for i, text in enumerate(user_texts):
        latest = i == len(user_texts) - 1
        for key, pat in _CLEAR.items():
            if pat.search(text or ""):
                out.pop(key, None)
        for k, v in stated_constraints(text or "").items():
            if k in PERSISTENT or latest:
                out[k] = v
    return out
