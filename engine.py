"""Content retrieval and dual-lane reranking, without a remote model."""

import gzip
from hashlib import sha256
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from library import affinity, popularity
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
        packed = index.read_bytes()
        rows = json.loads(gzip.decompress(packed))
        # The overlay belongs to this snapshot. Never join it onto a custom index.
        editions = {}
        if index.resolve() == (ROOT / "data/index.json.gz").resolve():
            path = index.with_name("editions.json.gz")
            if path.exists():
                overlay = json.loads(gzip.decompress(path.read_bytes()))
                if overlay.get("index_sha256") == sha256(packed).hexdigest():
                    editions = overlay["entries"]
        self.cards = {}
        self.candidates = lru_cache(maxsize=64)(self._candidates)
        self.index = {field: defaultdict(list) for field in ("baseline", "vector")}
        self.vectors = {}
        self.searchable = {}
        self.features = {}
        self.series = defaultdict(list)
        self.popularity = {}
        self.posters = {}
        paths = [ROOT / "web/posters"]
        if media:
            paths.append(media / "web/posters")
        for folder in paths:
            for f in folder.glob("*.jpg"):
                self.posters[f.stem] = f
        for row in rows:
            k = row["work_id"]
            if not re.fullmatch(r"jw_[a-z]+\d+", k) or k in self.cards:
                raise ValueError(f"Unexpected catalog key {k}")
            row["poster"] = k in self.posters
            row["rating"] = row["imdb_score"] or row["tmdb_score"] or row["douban_score"] or 0
            self.popularity[k] = popularity(row)
            if row["series"]:
                self.series[row["series"]].append(k)
            originals = [row["title"], row["zh"], *row.pop("aliases")]
            row.update(editions.pop(k, {}))
            if originals[0] != row["title"]:
                row["catalog_title"] = originals[0]
            row["zh"] = row["zh"] or row["title"]
            names = [row["title"], row["zh"], *originals, row["series"],
                     row.get("series_zh", ""), row.get("series_en", "")]
            self.searchable[k] = tuple(dict.fromkeys(clean(t) for t in names if t))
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
        for name, keys in self.series.items():
            # These collections have unambiguous release order and no spin-offs in the index.
            if name not in {
                "Harry Potter · 哈利·波特",
                "John Wick · 疾速追杀",
                "The Matrix · 黑客帝国",
                "The Conjuring · 招魂",
                "阿凡达",
                "头脑特工队",
                "Inside Out · 头脑特工队",
                "哪吒之魔童",
            }:
                continue
            for n, k in enumerate(sorted(keys, key=lambda k: self.cards[k]["year"]), 1):
                if name.startswith("John Wick") and len(keys) != 4:
                    continue
                self.searchable[k] += tuple(clean(part) + str(n) for part in name.split(" · "))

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
                n = card["imdb_votes"] or card["pop"] * 50
                quality = (n * (card["rating"]) + 3000 * 6.5) / (n + 3000) / 10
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
        self,
        seed,
        second="",
        mode="discovery",
        x=0.5,
        k=5,
        minimum=0,
        avoid=False,
        exclude=(),
        check=None,
        profile=None,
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
                or entry["rating"] < minimum
                or (check and not check(entry))
            ):
                continue
            if second:
                other = lists[1].get(j, 0)
                if not other:
                    continue
                first = 2 * first * other / (first + other)
            if profile:
                first *= 1 + 0.4 * affinity(entry, profile)
            lane = "same" if entry["category"] == source["category"] else "cross"
            lanes[lane].append((j, first))
        result = {}
        shown = set()
        for lane, pool in lanes.items():
            pool.sort(key=lambda p: (-p[1], p[0]))
            candidates = []
            series = shown.copy()
            for key, val in pool:
                group = self.cards[key]["series"]
                if group and group in series:
                    continue
                if group:
                    series.add(group)
                candidates.append((key, val))
                if len(candidates) == 120:
                    break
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
                shown.add(self.cards[j]["series"])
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
