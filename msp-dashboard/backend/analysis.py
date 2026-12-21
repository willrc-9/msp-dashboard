"""Knowledge Gap Finder: group closed tickets, then check each group against Hudu KB articles."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime

from .config import settings
from .services import hudu
from .timeutil import month_label, to_ms

STOP = set("""
a an the to of for on in at by with and or but not no is are was were be been it its this that
these those from after before when while into out up down over under again my our your their
his her we i you they he she can cant cannot unable need needs needed please help issue issues
problem problems error errors request requests new user users working work works wont doesnt
does do did has have had having getting get got
""".split())

MATCH_TITLE = 0.6      # share of category words that must appear in the article title
MATCH_CONTENT = 0.85   # ...or in the article body, if the title also shares the Type word


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower())
            if w not in STOP and len(w) > 1]


def _token_set(text: str) -> set[str]:
    return set(tokens(text))


def _group_tickets(closed: list[dict]) -> dict[str, dict]:
    """Group by Type / SubType; blank ones fall back to a shared summary keyword."""
    groups: dict[str, dict] = {}
    untyped: list[dict] = []

    for t in closed:
        type_, sub = t["type"], t["sub_type"]
        if not type_ and not sub:
            untyped.append(t)
            continue
        label = f"{type_} / {sub}" if type_ and sub else (type_ or sub)
        g = groups.setdefault(label.lower(), {
            "category": label, "type": type_, "sub_type": sub, "keyword": None, "tickets": []})
        g["tickets"].append(t)

    # Keyword fallback: give each untyped ticket its most common summary word.
    freq = Counter(w for t in untyped for w in set(tokens(t["summary"])))
    for t in untyped:
        words = tokens(t["summary"])
        if not words:
            continue
        best = sorted(set(words), key=lambda w: (-freq[w], words.index(w)))[0]
        g = groups.setdefault(f"untyped:{best}", {
            "category": f"Untyped: {best}", "type": "", "sub_type": "",
            "keyword": best, "tickets": []})
        g["tickets"].append(t)
    return groups


def _find_article(group: dict, index: list[dict]) -> dict | None:
    if group["keyword"]:
        primary, secondary = {group["keyword"]}, set()
    else:
        primary = _token_set(group["sub_type"]) or _token_set(group["type"])
        secondary = _token_set(group["type"]) if group["sub_type"] else set()
    if not primary:
        return None

    best, best_key = None, None
    for art in index:
        title_hits = len(primary & art["title_tokens"]) / len(primary)
        body_hits = len(primary & art["body_tokens"]) / len(primary) if art["body_tokens"] else 0.0
        type_hit = (not secondary) or bool(secondary & art["title_tokens"])
        if not (title_hits >= MATCH_TITLE or (body_hits >= MATCH_CONTENT and type_hit)):
            continue
        score = title_hits + 0.5 * body_hits + (0.25 if secondary and type_hit else 0)
        key = (score, art["updated_ms"] or 0)
        if best_key is None or key > best_key:
            best, best_key = art, key
    return best


def empty_gaps(now: datetime) -> dict:
    return {
        "month_label": month_label(now),
        "stats": {"closed_tickets": 0, "categories": 0, "documented": 0,
                  "no_doc": 0, "outdated": 0, "coverage_pct": None},
        "leaderboard": [],
        "all_categories": [],
        "hudu_kb_url": hudu.kb_url(),
    }


def build_gaps(closed: list[dict], articles: list[dict], now: datetime) -> dict:
    now_ms = to_ms(now)
    outdated_ms = settings.outdated_days * 86_400_000
    index = [{**a, "title_tokens": _token_set(a["title"]), "body_tokens": _token_set(a["content"])}
             for a in articles]

    rows = []
    for g in _group_tickets(closed).values():
        art = _find_article(g, index)
        if art is None:
            status, label = "no_doc", "No Doc Found"
        elif art["updated_ms"] and now_ms - art["updated_ms"] > outdated_ms:
            status, label = "outdated", f"Outdated (>{round(settings.outdated_days / 30.4)} mo)"
        else:
            status, label = "documented", "Documented"
        rows.append({
            "category": g["category"],
            "type": g["type"],
            "sub_type": g["sub_type"],
            "count": len(g["tickets"]),
            "status": status,
            "status_label": label,
            "article_title": art["title"] if art else None,
            "last_updated_ms": art["updated_ms"] if art else None,
            "link": art["url"] if art else hudu.kb_url(),
            "link_kind": "article" if art else "kb",
            "examples": [t["summary"] for t in g["tickets"][:2]],
        })

    order = {"no_doc": 0, "outdated": 1, "documented": 2}
    rows.sort(key=lambda r: (-r["count"], order[r["status"]], r["category"].lower()))
    gaps = [r for r in rows if r["status"] != "documented"]
    gaps.sort(key=lambda r: (-r["count"], order[r["status"]], r["category"].lower()))
    leaderboard = [{"rank": i + 1, **r} for i, r in enumerate(gaps[: settings.gap_top_n])]

    stats = defaultdict(int)
    for r in rows:
        stats[r["status"]] += 1
    total_cats = len(rows)
    return {
        "month_label": month_label(now),
        "stats": {
            "closed_tickets": len(closed),
            "categories": total_cats,
            "documented": stats["documented"],
            "no_doc": stats["no_doc"],
            "outdated": stats["outdated"],
            "coverage_pct": round(100 * stats["documented"] / total_cats) if total_cats else None,
        },
        "leaderboard": leaderboard,
        "all_categories": rows[:15],
        "hudu_kb_url": hudu.kb_url(),
    }
