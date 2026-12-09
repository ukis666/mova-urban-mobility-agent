"""Grounded fallback answer rendered deterministically from verified route data (brief §13.6).

Used only when the model's answer still contains unverified values after one correction attempt.
Every number comes from the route engine result; the text says so (transparent fallback).
"""

from __future__ import annotations

import re

_TR_CHARS = re.compile("[çğıöşüÇĞİÖŞÜ]")   # no IGNORECASE: it would let "ı" match "i"
_TR_WORDS = re.compile(r"\b(nasıl|ne kadar|rota|hangi|giderim|gitmek|en ucuz|en hızlı|evden|kredi|peki|hala)\b", re.I)


def is_turkish(text: str) -> bool:
    return bool(_TR_CHARS.search(text or "") or _TR_WORDS.search(text or ""))


def _line(o: dict, tr: bool) -> str:
    if tr:
        return (f"{o['label']}: {o['total_time_min']} dk, varış {o['arrival_time']}, {o['fare_credits']} kredi, "
                f"{o['walking_distance_m']} m yürüyüş, {o['transfers']} aktarma")
    return (f"{o['label']}: {o['total_time_min']} min, arrives {o['arrival_time']}, {o['fare_credits']} credits, "
            f"{o['walking_distance_m']} m walking, {o['transfers']} transfer(s)")


def render_route_summary(routes: dict, user_text: str) -> str:
    tr = is_turkish(user_text)
    opts = {o["route_id"]: o for o in routes.get("options", [])}
    s = routes.get("summary", {})
    sc = routes.get("scenario", {})
    head = (f"Rota motorundan doğrulanmış sonuç ({routes['origin']['name']} → {routes['destination']['name']}, "
            f"kalkış {routes.get('simulation_time')}, revizyon {sc.get('revision')}):" if tr else
            f"Verified result from the route engine ({routes['origin']['name']} → {routes['destination']['name']}, "
            f"departing {routes.get('simulation_time')}, revision {sc.get('revision')}):")
    lines = [head]
    alerts = [d["description"] for d in sc.get("disruptions", [])]
    if alerts:
        lines.append(("Aktif aksaklıklar: " if tr else "Active disruptions: ") + "; ".join(alerts) + ".")
    constrained = any(o.get("constraints") for o in opts.values())
    picks = [("fastest_route_id", "En hızlı" if tr else "Fastest"),
             ("cheapest_route_id", "En ucuz" if tr else "Cheapest"),
             ("most_reliable_route_id", "En güvenilir" if tr else "Most reliable")]
    if constrained:
        picks.insert(0, ("fastest_valid_route_id", "Tüm kısıtları sağlayan en hızlı" if tr else
                         "Fastest option meeting all your constraints"))
    shown = set()
    for key, name in picks:
        rid = s.get(key)
        if rid and rid in opts and (rid not in shown or key == "fastest_valid_route_id"):
            lines.append(f"- {name}: {_line(opts[rid], tr)}")
            shown.add(rid)
    if constrained and not s.get("fastest_valid_route_id"):
        lines.append("- Hiçbir seçenek tüm kısıtları sağlamıyor." if tr else "- No option meets all your constraints.")
    lines.append("Değerler simülasyon tahminidir; garanti değildir." if tr else
                 "Values are simulation estimates, not guarantees.")
    return "\n".join(lines)
