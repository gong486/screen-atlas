"""Indexed gzip members keep full plots and credits out of the ranking engine."""

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

DATA = Path(__file__).resolve().parent / "data"

# Only retain known platform title routes. A historical page is not an availability guarantee.
ROUTES = {
    "v.qq.com": ("腾讯视频", r"/(?:x/cover|detail|cover)/[\w/.-]+\.html"),
    "v.youku.com": ("优酷", r"/v_show/id_[\w=-]+\.html"),
    "list.youku.com": ("优酷", r"/show/id_[\w=-]+\.html"),
    "www.iqiyi.com": ("爱奇艺", r"/[\w-]+\.html"),
    "www.bilibili.com": ("哔哩哔哩", r"/bangumi/(?:play|media)/[\w-]+/?"),
    "www.mgtv.com": ("芒果 TV", r"/[bh]/[\d/]+\.html"),
    "www.1905.com": ("1905 电影网", r"/vod/play/\d+\.shtml"),
    "vip.1905.com": ("1905 电影网", r"/play/\d+\.shtml"),
    "m.miguvideo.com": ("咪咕视频", r"/mgs/msite/prd/detail\.html"),
    "www.acfun.cn": ("AcFun", r"/bangumi/aa[\d_]+"),
    "www.huanxi.com": ("欢喜首映", r"/play_\d+\.shtml"),
    "www.ixigua.com": ("西瓜视频", r"/cinema/album/[\w-]+"),
    "www.netflix.com": ("Netflix", r"/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:watch|title)/\d+/?"),
    "www.disneyplus.com": ("Disney+", r"/(?:browse/entity-|series/|movies/)[\w/-]+"),
    "tv.apple.com": ("Apple TV", r"/(?:\w{2}/)?(?:show|movie)/[\w%/.-]+"),
    "www.crunchyroll.com": ("Crunchyroll", r"/series/[\w/-]+"),
    "www.hulu.com": ("Hulu", r"/(?:series|movie)/[\w/-]+"),
    "www.primevideo.com": ("Prime Video", r"/detail/[\w/-]+"),
}


def official(url):
    try:
        p = urlsplit(url)
    except ValueError:
        return None
    if p.netloc not in ROUTES or p.scheme not in ("https", "http"):
        return None
    label, route = ROUTES[p.netloc]
    if not re.fullmatch(route, p.path) or ".." in p.path:
        return None
    target = "https://" + p.netloc + p.path
    if p.netloc == "m.miguvideo.com":
        cid = parse_qs(p.query).get("cid", [""])[0]
        if not cid.isdigit():
            return None
        target += "?cid=" + cid
    return dict(label=label, url=target, kind="official")


def destinations(card, urls=()):
    pages = {}
    for url in urls:
        item = official(url)
        if item:
            pages.setdefault(item["label"], item)
    # A provisional translation may be unknown to provider search engines.
    name = card.get("zh") or card["title"]
    if card.get("zh_source") in {"mt", "ai", "roman"}:
        name = card.get("catalog_title", card["title"])
    title = quote(name.removesuffix("（暂译）"), safe="")
    original = quote(card["title"], safe="")
    searches = [
        ("腾讯视频", "https://v.qq.com/x/search/?q=" + title),
        ("爱奇艺", "https://www.iqiyi.com/so/q_" + title),
        ("哔哩哔哩", "https://search.bilibili.com/bangumi?keyword=" + title),
    ]
    return (
        list(pages.values())
        + [dict(label=name, url=url, kind="search") for name, url in searches if name not in pages]
        + [
            dict(
                label="JustWatch · 美国",
                url="https://www.justwatch.com/us/search?q=" + original,
                kind="availability",
            )
        ]
    )


def pack_details(records, folder=DATA):
    """Write independently decompressible blocks and a tiny work-to-block map."""
    folder.mkdir(exist_ok=True, parents=True)
    keys = sorted(records)
    offsets = []

    def packed(data):
        return gzip.compress(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
            compresslevel=6,
            mtime=0,
        )

    with (folder / "details.json.gz").open("wb") as dest:
        for start in range(0, len(keys), 128):
            block = keys[start : start + 128]
            offsets.append((dest.tell(), block))
            dest.write(packed({k: records[k] for k in block}) + gzip.compress(b"\n", mtime=0))
    (folder / "details-map.json.gz").write_bytes(packed(offsets))


class Details:
    def __init__(self, folder=DATA):
        self.data = folder / "details.json.gz"
        self.locations = {}
        manifest = folder / "details-map.json.gz"
        if self.data.exists() and manifest.exists():
            slots = json.loads(gzip.decompress(manifest.read_bytes()))
            for (lo, keys), (hi, _) in zip(slots, slots[1:] + [[self.data.stat().st_size, []]]):
                location = (lo, hi)
                self.locations.update(dict.fromkeys(keys, location))
        self.block = lru_cache(maxsize=12)(self._read)

    def _read(self, lo, hi):
        with self.data.open("rb") as stream:
            stream.seek(lo)
            return json.loads(gzip.decompress(stream.read(hi - lo)))

    def get(self, card):
        key = card["work_id"]
        section = self.locations.get(key)
        entry = dict(self.block(*section).get(key, {})) if section else {}
        return {
            "synopsis": card.get("description", ""),
            "synopsis_zh": card.get("description_zh", ""),
            "directors": [],
            "cast": [],
            "creators": [],
            "runtime": None,
            "episodes": None,
            "original_title": card["title"],
            "region": card.get("region", ""),
            "watch": destinations(card, entry.pop("pages", [])),
            **entry,
        }
