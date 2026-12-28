"""Keep personal inputs separate from opt-in, account-level co-occurrence."""

import json
import logging
import math
import threading
import time
from collections import Counter, defaultdict
from contextlib import closing
from itertools import combinations

from library import WEIGHTS, facets


def weight(flags):
    return -4 if "skip" in flags else sum(WEIGHTS[x] for x in set(flags))


def personal(db, name):
    if not name:
        return {}
    scores = Counter()
    for wid, rating in db.execute(
        "SELECT work,rating FROM comments WHERE name=? AND hidden=0", (name,)
    ):
        scores[wid] += (rating - 3) * 1.5
    for (wid,) in db.execute(
        "SELECT DISTINCT work FROM list_items JOIN lists ON list_id=id WHERE name=?", (name,)
    ):
        scores[wid] += 1.6
    for wid, visits, updated in db.execute(
        """SELECT work,visits,updated FROM views JOIN users USING(name)
       WHERE name=? AND consent=1 ORDER BY updated DESC LIMIT 60""",
        (name,),
    ):
        scores[wid] += min(visits, 3) * 0.15 * 2 ** (-max(0, time.time() - updated) / 1209600)
    return scores


def profile(cards, marks, other):
    scores = Counter(other)
    for wid, flags in marks.items():
        if "skip" in flags:
            scores[wid] = -4
        else:
            scores[wid] += weight(flags)
    vector = Counter()
    for wid, value in scores.items():
        if wid not in cards:
            continue
        for tag, scale in facets(cards[wid]):
            vector[tag] += scale * max(-4, min(5, value))
    norm = math.sqrt(sum(v * v for v in vector.values()) + 16)
    return {k: v / norm for k, v in vector.items() if v}, scores


def aggregate(db):
    """At most one vote per account and title. Do not model the content of messages."""
    reputation = {}
    for wid, total, n in db.execute(
        "SELECT work,sum(rating-3),count(*) FROM comments WHERE hidden=0 GROUP BY work"
    ):
        reputation[wid] = total / (2 * (n + 5))
    events = defaultdict(Counter)
    for name, wid, flags in db.execute(
        "SELECT name,work,flags FROM marks JOIN users USING(name) WHERE consent=1"
    ):
        events[name][wid] = weight(json.loads(flags))
    for name, wid in db.execute("""SELECT DISTINCT name,work FROM lists JOIN users USING(name)
          JOIN list_items ON list_id=lists.id WHERE consent=1"""):
        if events[name][wid] >= 0:
            events[name][wid] += 1.6
    for name, wid, rating in db.execute(
        "SELECT name,work,rating FROM comments JOIN users USING(name) WHERE consent=1 AND hidden=0"
    ):
        if events[name][wid] >= 0:
            events[name][wid] += (rating - 3) * 1.5
    for name, wid, n in db.execute(
        "SELECT name,work,visits FROM views JOIN users USING(name) WHERE consent=1 AND visits>=2"
    ):
        if events[name][wid] >= 0:
            events[name][wid] += min(3, n) * 0.15
    votes = Counter()
    support = Counter()
    pairs = Counter()
    for rows in events.values():
        for wid, score in rows.items():
            votes[wid] += min(1, max(-1, score / 3))
            support[wid] += 1
        # Bound work for very large libraries and ignore mere glances.
        favorites = sorted([w for w, v in rows.most_common(40) if v >= 1.5])
        pairs.update(combinations(favorites, 2))
    boosts = {}
    for wid, n in support.items():
        if n >= 3:
            boosts[wid] = votes[wid] / (n + 8)
    links = defaultdict(dict)
    for (a, b), n in pairs.items():
        if n >= 3:
            links[a][b] = links[b][a] = n / (math.sqrt(support[a] * support[b]) + 5)
    return dict(ratings=reputation, boosts=boosts, links=dict(links), updated=int(time.time()))


class Maintenance:
    """One background worker per server. Readers always see a complete snapshot."""

    def __init__(self, accounts):
        self.accounts = accounts
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.failed = False
        self.rebuild()
        self.worker = threading.Thread(target=self.run, daemon=True, name="atlas-maintenance")
        self.worker.start()

    def rebuild(self):
        self.accounts.cleanup()
        with closing(self.accounts.connect()) as db:
            db.execute("BEGIN")
            self.snapshot = aggregate(db)
        self.failed = False

    def run(self):
        while not self.stop.is_set():
            changed = self.wake.wait(3600)
            if changed and self.stop.wait(1):
                return
            self.wake.clear()
            try:
                self.rebuild()
            except Exception:
                self.failed = True
                logging.exception("Could not refresh recommendations")
                self.stop.wait(10)

    def close(self):
        self.stop.set()
        self.wake.set()
        self.worker.join(timeout=3)
