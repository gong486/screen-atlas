"""Daily shelves and a controllable similarity / exploration tradeoff."""

import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from features import GENRES
from library import affinity, predicate
from themes import EN_MOTIFS, WEIGHTS

FORM_EN = {
    "真人电影": "live-action film",
    "真人剧集": "live-action series",
    "动画电影": "animated film",
    "动画剧集": "animated series",
}


def label(key, en=False):
    if not en:
        return GENRES.get(key, key)
    return EN_MOTIFS.get(key, {"scifi": "sci-fi", "documentation": "documentary"}.get(key, key))


def signals_for(scores, snapshot):
    pairs = Counter()
    for key, strength in scores.most_common(20):
        if strength < 1:
            break
        for k, v in snapshot["links"].get(key, {}).items():
            pairs[k] = max(pairs[k], v)
    return pairs


def has_art(w):
    # Several historical stills reject embedded requests. Keep them searchable
    # and prefer other editions when building the visual shelves.
    return w["poster"] or (w["cover"] and ".doubanio.com/" not in w["cover"])


def social(snapshot, k):
    return snapshot["ratings"].get(k, 0) + snapshot["boosts"].get(k, 0)


def envelope(c, w, check, zh, en):
    if w["series"]:
        w = dict(w, size=sum(check(c.cards[k]) for k in c.series[w["series"]]))
    return {"work": w, "reason": zh, "reason_en": en}


def daily(c, q, marks, profile, scores, snap, day=None):
    today = day or datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    rng = random.Random(today)
    check = predicate({**q, "shelf": "", "group": "", "hide": q.get("hide", True)}, marks)
    peers = signals_for(scores, snap)
    genres = defaultdict(list)
    pool = []
    for k, w in c.cards.items():
        if not check(w) or k in scores and scores[k] < -1:
            continue
        personal = affinity(w, profile)
        score = (
            c.popularity[k]
            + 5 * personal
            + 2 * peers[k]
            + 1.8 * social(snap, k)
            + rng.uniform(-0.85, 0.85)
        )
        if not has_art(w):
            score -= 1.0
        if k in marks:
            score -= 1.7
        if w["description_zh"]:
            score += 0.4
        pool.append((score + (0.95 if w["poster"] else 0), k))
        for g in w["genres"]:
            if g not in ("european", "animation", "news", "talk", "soap", "reality"):
                genres[g].append((score, k))
    popular = [g for g, v in genres.items() if len(v) >= 6]
    popular.sort(key=lambda g: profile.get(g, 0) + rng.random() * 0.45, reverse=True)
    seen = set()
    sources = [c.cards[k] for k, v in scores.most_common(24) if v >= 1 and k in c.cards]

    def pick(rows, channel=None):
        results = []
        cats = Counter()
        order = sorted(rows, reverse=True)
        if not channel and not profile and not q.get("category"):
            # Start with four different formats. Give local posters priority in cold starts.
            by_format = defaultdict(list)
            for _, k in order:
                w = c.cards[k]
                if w["poster"] and w["description_zh"] and len(by_format[w["category"]]) < 24:
                    by_format[w["category"]].append(k)
            deck = list(by_format.values())
            rng.shuffle(deck)
            for bucket in deck:
                rng.shuffle(bucket)
            order = [(0, k) for batch in zip(*deck) for k in batch] + order
        # Prefer two per format, then fill any remaining places for narrow filters.
        overflow = []
        if not channel and not q.get("category"):
            first = []
            groups = set()
            for pair in order:
                w = c.cards[pair[1]]
                group = w["series"] or w.get("same_film") or pair[1]
                if group in groups:
                    continue
                groups.add(group)
                cats[w["category"]] += 1
                (first if cats[w["category"]] <= 2 else overflow).append(pair)
                if len(first) == 6:
                    break
            order = first + overflow
        for _, k in order:
            w = c.cards[k]
            group = w["series"] or w.get("same_film") or k
            if group in seen:
                continue
            seen.add(group)
            tags = sorted(
                w["tags"] + [g for g in w["genres"] if g not in (channel, "animation")],
                key=lambda t: -WEIGHTS.get(t, 0.55),
            )
            tag = next((t for t in tags if profile.get(t, 0) > 0), None)
            ref = next(
                (
                    s
                    for s in sources
                    if s["work_id"] != k and tag and (tag in s["tags"] or tag in s["genres"])
                ),
                None,
            )
            if peers[k] > 0.1:
                zh, en = "与你收藏偏好相近的观众也喜欢", "Also liked by viewers with similar taste"
            elif ref:
                zh, en = (
                    f"和《{ref['zh'].removesuffix('（暂译）')}》一样，有{label(tag)}元素",
                    f"Like {ref['title']} · {label(tag, True)}",
                )
            elif snap["ratings"].get(k, 0) > 0.25:
                zh, en = "社区好评作品", "Highly rated by the community"
            else:
                cue = next(iter(tags), channel)
                zh, en = (
                    (
                        f"{label(cue)} · {w['category']}",
                        f"{label(cue, True)} · {FORM_EN[w['category']]}",
                    )
                    if cue
                    else (
                        f"{w['year']} 年的{w['category']}",
                        f"{w['year']} · {FORM_EN[w['category']]}",
                    )
                )
            results.append(envelope(c, w, check, zh, en))
            if len(results) == 6:
                break
        return results

    front = pick(pool)
    channels = []
    for g in popular:
        titles = pick(genres[g], g)
        if not titles:
            continue
        channels.append(
            dict(label=label(g), label_en=label(g, True).title(), genre=g, items=titles)
        )
        if len(channels) == 3:
            break
    return dict(daily=front, channels=channels, day=today)


def related(c, q, marks, profile, snap):
    key = q["id"]
    source = c.cards[key]
    x = float(q.get("x", 0.35))
    anchor = q.get("anchor", "")
    if not 0 <= x <= 1 or (anchor and anchor not in source["tags"] + source["genres"]):
        raise ValueError
    check = predicate({**q, "shelf": "", "group": "", "hide": q.get("hide", True)}, marks)
    ga, ta, _ = c.features[key]
    rows = []
    links = snap["links"].get(key, {})
    for k, similarity in c.candidates(key, "discovery").items():
        w = c.cards[k]
        if source.get("same_film") and w.get("same_film") == source["same_film"]:
            continue
        gb, tb, _ = c.features[k]
        if anchor and anchor not in gb and anchor not in tb:
            continue
        if not check(w):
            continue
        cross = source["category"] != w["category"]
        fresh = len(gb - ga) / max(1, len(gb))
        shared = bool(ta & tb)
        # Keep at least one link to the source. Reward format and genre changes separately.
        score = (
            (1 - 0.58 * x) * similarity
            + (0.16 * (1 - x) if not cross else 0.22 * x)
            + 0.16 * x * fresh
            + 0.11 * x * shared
        )
        score += (
            0.09 * affinity(w, profile)
            + 0.11 * links.get(k, 0)
            + 0.05 * social(snap, k)
            + 0.009 * c.popularity[k]
        )
        if not has_art(w):
            score -= 0.22
        if not w["rating"]:
            score -= 0.08
        rows.append((score, k))
    pool = sorted(rows, reverse=True)[:160]
    penalty = Counter()
    out = []
    while pool and len(out) < 12:
        _, k = max(pool, key=lambda p: p[0] - (0.03 + 0.42 * x) * penalty[p[1]])
        w = c.cards[k]
        cue = c.cues(key, k)
        common = anchor or max(
            cue["tags"] + cue["genres"], key=lambda t: WEIGHTS.get(t, 0.55), default=None
        )
        added = sorted(c.features[k][0] - ga - {"animation"})
        if common:
            zh, en = f"同样涉及{label(common)}", f"Shared · {label(common, True)}"
            if anchor:
                zh = f"保留{label(anchor)}"
            if cue["tags"] and len(cue["tags"]) >= 2 and not anchor:
                zh = "、".join(cue["tags"][:2])
        elif cue["words"]:
            zh, en = f"剧情关键词「{cue['words'][0]}」", f"Plot keyword · {cue['words'][0]}"
        else:
            zh, en = "剧情文本相近", "Similar plot language"
        if added:
            if w["category"] != source["category"]:
                zh = (
                    f"{label(common)} · {label(added[0])}{w['category']}"
                    if common
                    else zh + f" · {label(added[0])}"
                )
            else:
                zh += f"，融入{label(added[0])}"
            en += f" + {label(added[0], True)}"
        elif w["category"] != source["category"]:
            zh += f"，换成{w['category']}"
            en += f" · {FORM_EN[w['category']]}"
        out.append(envelope(c, w, check, zh, en))
        pool = [
            p
            for p in pool
            if p[1] != k
            and not (w.get("same_film") and c.cards[p[1]].get("same_film") == w["same_film"])
            and not (w["series"] and c.cards[p[1]]["series"] == w["series"])
        ]
        for _, other in pool:
            penalty[other] = max(penalty[other], c.redundancy(k, other))
    return {"items": out}
