"""Content retrieval and dual-lane reranking, without a remote model."""

import gzip
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from themes import WEIGHTS

ROOT = Path(__file__).resolve().parent
MODES = ("baseline", "vector", "diverse", "discovery")


def clean(s):
    return re.sub(r"\W+", "", s.casefold())


def overlap(a, b):
    return len(a & b) / max(1, len(a | b))


def cosine(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(i, 0) for i, v in a.items())


class Catalog:
    def __init__(self, index=ROOT / "data/index.json.gz", media=None):
        rows = json.loads(gzip.decompress(index.read_bytes()))
        self.cards = {}
        self.candidates = lru_cache(maxsize=64)(self._candidates)
        self.index = {field: defaultdict(list) for field in ("baseline", "vector")}
        self.vectors = {}
        self.searchable = {}
        self.features = {}
        self.media = media
        descriptions = {}
        if media:
            data = media / "backend/data/works.json"
            local = media / "web/l10n.js"
            descriptions = {r["work_id"]: r["synopsis"] for r in json.loads(data.read_text("utf8"))}
            translated = json.loads(local.read_text("utf8").split("=", 1)[-1].strip().rstrip(";"))[
                "works"
            ]
        for row in rows:
            k = row["work_id"]
            if not re.fullmatch(r"jw_[a-z]+\d+", k) or k in self.cards:
                raise ValueError(f"Unexpected catalog key {k}")
            if media:
                row["description"] = descriptions.get(k, "")
                row["description_zh"] = translated.get(k, {}).get("synopsis_zh", "")
                row["poster"] = (media / "web/posters" / f"{k}.jpg").is_file()
            self.searchable[k] = tuple(
                clean(t) for t in [row["title"], row["zh"], *row.pop("aliases")]
            )
            self.features[k] = tuple(set(row[name]) for name in ("genres", "tags", "keys"))
            for name, postings in self.index.items():
                values = dict(row.pop(name))
                for token, val in values.items():
                    postings[token].append((k, val))
                if name == "vector":
                    self.vectors[k] = values
                else:
                    self.vectors["b" + k] = values
            self.cards[k] = row

    def search(self, q="", category="", offset=0, limit=20):
        term = clean(q)
        rows = []
        for k, names in self.searchable.items():
            if category and self.cards[k]["category"] != category:
                continue
            if q and (not term or not any(term in t for t in names)):
                continue
            rows.append(
                (
                    term not in names,
                    not any(t.startswith(term) for t in names),
                    -(self.cards[k]["imdb_votes"] or 0),
                    k,
                )
            )
        rows.sort()
        return {
            "total": len(rows),
            "items": [self.cards[x[-1]] for x in rows[offset : offset + limit]],
        }

    def _candidates(self, k, mode):
        field = "baseline" if mode == "baseline" else "vector"
        query = self.vectors["b" + k if field == "baseline" else k]
        scores = defaultdict(float)
        for token, v in query.items():
            for j, value in self.index[field][token]:
                scores[j] += v * value
        ga, ta, _ka = self.features[k]
        group = {"梦境与潜意识", "记忆与身份", "虚拟现实与意识"}
        out = []
        for j, cos in scores.items():
            if j == k or self.searchable[k][0] == self.searchable[j][0]:
                continue
            card = self.cards[j]
            gb, tb, _kb = self.features[j]
            common = ga & gb
            shared = ta & tb
            if mode == "discovery":
                mind = bool(ta & group and tb & group)
                if not (shared or mind or common or cos >= 0.04):
                    continue
                motif = sum(WEIGHTS[t] for t in sorted(shared)) / max(
                    1, sum(WEIGHTS[t] for t in sorted(ta))
                )
                if mind:
                    motif = max(0.65, motif)
                genre = sum(3 if t in {"drama", "family", "comedy"} else 10 for t in common) / max(
                    10, sum(3 if t in {"drama", "family", "comedy"} else 10 for t in ga)
                )
                n = card["imdb_votes"] or 0
                quality = (n * (card["imdb_score"] or 0) + 3000 * 6.5) / (n + 3000) / 10
                rel = (0.42 * motif + 0.24 * genre + 0.24 * min(1, cos / 0.25) + 0.10 * quality) * (
                    0.5 + 0.7 * quality
                )
                if not common:
                    rel *= 0.65
                if gb & {"documentation", "reality"} and not common & {"documentation", "reality"}:
                    rel *= 0.65
            else:
                rel = cos
            if rel > 0:
                out.append((j, rel))
        return dict(out)

    def redundancy(self, k, j):
        ga, ta, ka = self.features[k]
        gb, tb, kb = self.features[j]
        return (
            0.35 * cosine(self.vectors[k], self.vectors[j])
            + 0.25 * overlap(ga, gb)
            + 0.2 * overlap(ta, tb)
            + 0.2 * overlap(ka, kb)
        )

    def cues(self, a, b):
        ga, ta, ka = self.features[a]
        gb, tb, kb = self.features[b]
        return {"tags": sorted(ta & tb), "genres": sorted(ga & gb), "words": sorted(ka & kb)}

    def rank(
        self, seed, second="", mode="discovery", x=0.5, k=5, minimum=0, avoid=False, exclude=()
    ):
        if (
            mode not in MODES
            or not 0 <= x <= 1
            or not 0 <= minimum <= 10
            or not 1 <= k <= 10
            or second == seed
        ):
            raise ValueError("Invalid request")
        ids = [seed, second] if second else [seed]
        source = self.cards[seed]
        method = "vector" if mode == "diverse" else mode
        lists = [self.candidates(i, method) for i in ids]
        lanes = {"same": [], "cross": []}
        skip = set(exclude) | set(ids)
        for j, first in lists[0].items():
            entry = self.cards[j]
            if (
                j in skip
                or (avoid and "horror" in entry["genres"])
                or (entry["imdb_score"] or 0) < minimum
            ):
                continue
            if second:
                other = lists[1].get(j, 0)
                if not other:
                    continue
                first = 2 * first * other / (first + other)
            lane = "same" if entry["category"] == source["category"] else "cross"
            lanes[lane].append((j, first))
        result = {}
        for lane, pool in lanes.items():
            pool.sort(key=lambda p: (-p[1], p[0]))
            candidates = pool[:120]
            chosen = []
            if not candidates:
                result[lane] = {"items": [], "count": 0}
                continue
            top = candidates[0][1]
            penalty = defaultdict(float)
            while candidates and len(chosen) < k:
                weight = 0.08 + 0.65 * x if mode in ("discovery", "diverse") else 0

                def score(pair, top=top, weight=weight, penalty=penalty):
                    j, rel = pair
                    return rel / top - weight * penalty[j]

                j, rel = max(candidates, key=score)
                chosen.append(
                    {
                        "work": self.cards[j],
                        "cues": [self.cues(i, j) for i in ids],
                        "relevance": round(rel, 5),
                        "redundancy": round(penalty[j], 5),
                    }
                )
                candidates = [
                    pair
                    for pair in candidates
                    if self.searchable[pair[0]][0] != self.searchable[j][0]
                ]
                if weight:
                    for other, _ in candidates:
                        penalty[other] = max(penalty[other], self.redundancy(j, other))
            result[lane] = {"items": chosen, "count": len(pool)}
        return result
