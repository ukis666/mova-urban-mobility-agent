"""Location resolver: maps free-text place names (English/Turkish) to stable location IDs."""

from __future__ import annotations

import difflib
import re
import unicodedata

from mova.domain.city import City, Location

_TR_MAP = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                         "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})
_FILLERS = ("the ", "my ", "to ", "from ")


def normalize(text: str) -> str:
    text = text.translate(_TR_MAP).casefold()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9_ ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_fillers(q: str) -> str:
    changed = True
    while changed:
        changed = False
        for f in _FILLERS:
            if q.startswith(f):
                q = q[len(f):]
                changed = True
    return q


def _describe(loc: Location, city: City) -> dict:
    node = city.nodes[loc.node]
    return {"location_id": loc.id, "name": loc.name, "kind": loc.kind, "district": node.district}


def resolve(city: City, query: str) -> dict:
    """Resolve a place description. Returns a structured result with status
    'resolved' | 'ambiguous' | 'not_found' (never guesses between equally good matches)."""
    raw = (query or "").strip()
    q = normalize(raw)
    if not q:
        return {"ok": False, "error": {"code": "invalid_query", "message": "The location query is empty."}}

    if q in city.locations:  # already a location ID
        return {"ok": True, "status": "resolved", "query": raw, "match_type": "id",
                "location": _describe(city.locations[q], city)}

    variants = {q, _strip_fillers(q)}
    exact: list[Location] = []
    for loc in city.locations.values():
        names = {normalize(loc.name)} | {normalize(a) for a in loc.aliases}
        if variants & names:
            exact.append(loc)
    if len(exact) == 1:
        return {"ok": True, "status": "resolved", "query": raw, "match_type": "exact",
                "location": _describe(exact[0], city)}
    if len(exact) > 1:
        return {
            "ok": True, "status": "ambiguous", "query": raw,
            "message": f"'{raw}' matches {len(exact)} places. Ask the user which one they mean.",
            "candidates": [_describe(loc, city) for loc in exact],
        }

    # Partial matching: a known name/alias appears as whole words inside the query, or vice versa.
    q2 = _strip_fillers(q)
    scores: dict[str, float] = {}
    for loc in city.locations.values():
        best = 0.0
        for cand in {normalize(loc.name)} | {normalize(a) for a in loc.aliases}:
            if not cand:
                continue
            if re.search(rf"\b{re.escape(cand)}\b", q2):
                best = max(best, float(len(cand)))
            elif len(q2) >= 4 and re.search(rf"\b{re.escape(q2)}\b", cand):
                best = max(best, len(q2) * 0.8)
        if best > 0:
            scores[loc.id] = best
    if scores:
        top = max(scores.values())
        winners = [lid for lid, s in scores.items() if s == top]
        if len(winners) == 1:
            return {"ok": True, "status": "resolved", "query": raw, "match_type": "partial",
                    "location": _describe(city.locations[winners[0]], city)}
        return {
            "ok": True, "status": "ambiguous", "query": raw,
            "message": f"'{raw}' could refer to several places. Ask the user which one they mean.",
            "candidates": [_describe(city.locations[lid], city) for lid in winners],
        }

    vocabulary: dict[str, str] = {}
    for loc in city.locations.values():
        vocabulary[normalize(loc.name)] = loc.id
        for a in loc.aliases:
            vocabulary.setdefault(normalize(a), loc.id)
    close = difflib.get_close_matches(q2, list(vocabulary), n=3, cutoff=0.75)
    suggestions = []
    for c in close:
        loc = city.locations[vocabulary[c]]
        if loc.id not in [s["location_id"] for s in suggestions]:
            suggestions.append(_describe(loc, city))
    return {
        "ok": True, "status": "not_found", "query": raw,
        "message": f"No place called '{raw}' exists in the simulated city. Do not invent a route.",
        "suggestions": suggestions,
        "known_places": sorted({loc.name for loc in city.locations.values()}),
    }
