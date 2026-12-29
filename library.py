"""Filtering, preference weights and series-aware pagination."""

import math
import random
from collections import Counter, defaultdict
from datetime import date
from itertools import zip_longest

FORMATS = ("真人电影", "动画电影", "真人剧集", "动画剧集")
WEIGHTS = {"like": 3, "want": 2, "seen": 0.5, "skip": -4}


def popularity(w):
    votes = max(w["imdb_votes"] or 0, w["pop"] * 50)
    return (w["rating"] or 0) * 0.42 + math.log1p(votes) * 0.34 + bool(w["description_zh"]) * 0.3


def facets(w):
    return (
        [(g, 1) for g in w["genres"]]
        + [(t, 2.5) for t in w["tags"]]
        + [(w["category"], 0.9)]
        + ([(w["series"], 3)] if w["series"] else [])
    )


def preferences(cards, marks):
    # Watched alone is a weak positive. Explicit negative feedback overrides it.
    weights = Counter()
    for key, flags in marks.items():
        if key not in cards:
            continue
        weight = -4 if "skip" in flags else sum(WEIGHTS[x] for x in flags)
        for name, scale in facets(cards[key]):
            weights[name] += weight * scale
    norm = math.sqrt(sum(v * v for v in weights.values()) + 16)
    return {k: v / norm for k, v in weights.items()}


def affinity(w, profile):
    if not profile:
        return 0
    f = facets(w)
    return sum(profile.get(k, 0) * v for k, v in f) / math.sqrt(sum(v * v for _, v in f))


def predicate(q, marks):
    category = q.get("category")
    genre = q.get("genre")
    deny = set(q.get("deny", []))
    minimum = float(q.get("min") or 0)
    start = int(q.get("from") or 0)
    end = int(q.get("to") or 9999)
    fear = q.get("fear", "")
    group = q.get("group", "")
    hide = q.get("hide", bool(q.get("seed")))
    shelf = q.get("shelf")
    offline_art = q.get("localArt") is True

    def check(w):
        flags = marks.get(w["work_id"], ())
        return (
            (not category or w["category"] == category)
            and (not offline_art or w["poster"])
            and (not genre or genre in w["genres"])
            and deny.isdisjoint(w["genres"])
            and (not group or group == w["series"])
            and (not shelf or shelf in flags)
            and (not hide or not ("seen" in flags or "skip" in flags))
            and (w["rating"] >= minimum and start <= (w["year"] or 0) <= end)
            and (
                not fear
                or (fear == "avoid" and "horror" not in w["genres"] and w["horror"] < 3)
                or (fear == "light" and w["horror"] <= 1)
                or str(w["horror"]) == fear
            )
        )

    return check


def browse(c, q, marks):
    from engine import clean

    check = predicate(q, marks)
    profile = preferences(c.cards, marks)

    def attach(w):
        out = dict(w)
        if w["series"] and not q.get("group"):
            out["size"] = sum(check(c.cards[k]) for k in c.series[w["series"]])
        return out

    if q.get("seed"):
        result = c.rank(
            q["seed"],
            q.get("second", ""),
            q.get("mode", "discovery"),
            float(q.get("x", 0.5)),
            k=6,
            check=check,
            profile=profile,
            exclude=q.get("omit", []),
        )
        for lane in result.values():
            for item in lane["items"]:
                item["work"] = attach(item["work"])
        return {"lanes": result, "seeds": [c.cards[k] for k in (q["seed"], q.get("second")) if k]}
    query = q.get("q", "").strip()
    term = clean(query)
    if query and not term:
        return {"total": 0, "matches": 0, "items": []}
    sort = q.get("sort", "")
    group = q.get("group")
    rows = []
    keys = c.series.get(group, []) if group else c.cards
    for key in keys:
        w = c.cards[key]
        if not check(w):
            continue
        names = c.searchable[key]
        if term and not any(term in n for n in names):
            continue
        score = c.popularity[key]
        if sort == "rating":
            score = w["rating"] + score * 0.0001
        elif sort == "year":
            score = w["year"] + score * 0.001
        elif group:
            score = -w["year"]
        elif not sort:
            score += affinity(w, profile) * 7
        rows.append(
            (
                term not in names if term else False,
                not any(n.startswith(term) for n in names) if term else False,
                -score,
                key,
            )
        )
    rows.sort()
    counted = set()
    items = []
    for *_, key in rows:
        w = c.cards[key]
        # Two providers can refer to one film. Keep both IDs valid on saved shelves.
        if not q.get("shelf") and w.get("same_film"):
            if w["same_film"] in counted:
                continue
            counted.add(w["same_film"])
        if w["series"] and not group and not q.get("shelf"):
            if w["series"] in counted:
                continue
            counted.add(w["series"])
        items.append(w)
    if not term and not group and not sort and not q.get("category") and not q.get("shelf"):
        # Keep smaller catalogs visible even when blockbusters dominate vote counts.
        buckets = defaultdict(list)
        for w in items:
            buckets[w["category"]].append(w)
        if not profile:
            # Rotate a small offline selection daily, independent of the original test titles.
            for cat, works in buckets.items():
                deck = [w for w in works if w["poster"] and w["description_zh"]][:42]
                random.Random(cat + date.today().isoformat()).shuffle(deck)
                front = deck[:6]
                top = {w["work_id"] for w in front}
                buckets[cat] = front + [w for w in works if w["work_id"] not in top]
        items = [w for batch in zip_longest(*(buckets[k] for k in FORMATS)) for w in batch if w]
    start = max(0, int(q.get("offset", 0)))
    return {
        "total": len(items),
        "matches": len(rows),
        "items": [attach(w) for w in items[start : start + (500 if group else 24)]],
    }
