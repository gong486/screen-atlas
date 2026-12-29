"""Summarize the installed snapshot without contacting artwork providers."""

import argparse
import csv
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from engine import Catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, help="Optional media root containing web/posters")
    parser.add_argument("--report", type=Path, help="Write records with only fragile artwork sources")
    args = parser.parse_args()
    cards = Catalog(media=args.media).cards.values()
    print(f"{len(cards):,} records")
    for lang in ("zh", "en"):
        sources = Counter(w.get(lang + "_source", "catalog") for w in cards)
        print(lang, dict(sources.most_common()))

    gaps = []
    for w in cards:
        if w["poster"]:
            continue
        hosts = {urlsplit(w.get(key, "")).hostname for key in ("cover", "alternate")}
        if not hosts.intersection({"image.tmdb.org", "images.metahub.space", "static.tvmaze.com"}):
            gaps.append(w)
    print("Local files:", sum(w["poster"] for w in cards))
    print("Extra poster URL:", sum(bool(w.get("alternate")) for w in cards))
    print("Only legacy or missing remote posters:", len(gaps))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            fields = ("work_id", "zh", "title", "year", "category", "cover")
            writer.writerow(fields)
            for w in gaps:
                row = [str(w.get(field, "")) for field in fields]
                writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in row])


if __name__ == "__main__":
    main()
