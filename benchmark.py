"""Sample ten works from each catalog category. These are offline diagnostics."""

import argparse
import json
import random
from itertools import combinations
from pathlib import Path
from statistics import mean

from engine import MODES, Catalog


def run(catalog):
    rng = random.Random(486)
    cards = catalog.cards
    seeds = []
    for category in sorted({w["category"] for w in cards.values()}):
        seeds.extend(
            rng.sample(sorted(k for k, w in cards.items() if w["category"] == category), 10)
        )
    results = []
    for mode in MODES:
        rows = [catalog.rank(seed, mode=mode, minimum=6) for seed in seeds]
        for lane in ("same", "cross"):
            lists = [[x["work"]["work_id"] for x in row[lane]["items"]] for row in rows]
            distances = [
                mean(1 - catalog.redundancy(a, b) for a, b in combinations(ids, 2))
                for ids in lists
                if len(ids) > 1
            ]
            results.append(
                {
                    "mode": mode,
                    "lane": lane,
                    "unique": len(set().union(*lists)),
                    "filled": sum(map(len, lists)),
                    "ild": round(mean(distances), 4),
                    "comparable": len(distances),
                }
            )
    return {"seeds": seeds, "rows": results}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=Path("data/benchmark.json"))
    args = cli.parse_args()
    report = run(Catalog())
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    for row in report["rows"]:
        print(row)
