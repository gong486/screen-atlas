"""Build a compact search index. Keep short previews and sparse feature vectors."""

import argparse
import collections
import gzip
import json
import math
import re
from pathlib import Path

from themes import PATTERNS

STOP = {
    "the",
    "for",
    "from",
    "she",
    "him",
    "her",
    "its",
    "into",
    "but",
    "with",
    "what",
    "why",
    "where",
    "who",
    "this",
    "they",
    "and",
    "are",
    "not",
    "has",
    "now",
    "will",
    "that",
    "after",
    "before",
    "their",
    "his",
    "when",
    "than",
    "can",
    "been",
    "them",
    "which",
    "these",
    "years",
    "one",
    "two",
    "three",
    "must",
    "about",
    "out",
    "all",
    "life",
    "man",
    "young",
    "old",
    "own",
    "how",
    "themselves",
    "while",
    "first",
    "find",
    "more",
    "new",
    "have",
    "only",
    "get",
    "being",
    "each",
    "other",
    "some",
    "just",
    "finds",
    "back",
    "himself",
    "herself",
    "world",
    "takes",
    "make",
    "most",
    "through",
    "down",
    "help",
    "over",
    "take",
    "becomes",
    "become",
    "against",
    "under",
    "between",
    "together",
    "day",
    "lives",
    "family",
    "best",
    "during",
    "does",
    "may",
    "off",
    "both",
    "story",
    "every",
    "you",
    "then",
    "was",
    "had",
    "time",
    "yet",
    "another",
    "very",
}
GENRES = {
    "adventure": "冒险",
    "mystery": "悬疑",
    "talk": "访谈",
    "musical": "歌舞",
    "soap": "肥皂剧",
    "news": "新闻",
    "action": "动作",
    "animation": "动画",
    "comedy": "喜剧",
    "crime": "犯罪",
    "documentation": "纪录片",
    "drama": "剧情",
    "european": "欧洲",
    "family": "家庭",
    "fantasy": "奇幻",
    "history": "历史",
    "horror": "恐怖",
    "music": "音乐",
    "reality": "真人秀",
    "romance": "爱情",
    "scifi": "科幻",
    "sport": "运动",
    "thriller": "惊悚",
    "war": "战争",
    "western": "西部",
}


def terms(t):
    return [v for v in re.findall("[a-z]{3,}", t.lower()) if v not in STOP]


# The expanded catalog includes Chinese-only synopses. Share motif IDs across
# both languages so e.g. "时间循环" and "time loop" meet in the same posting list.
ZH_PATTERNS = {
    "梦境与潜意识": "潜意识|梦境|梦中梦|梦到|被噩梦惊醒|反复.{0,4}噩梦|同一个噩梦",
    "记忆与身份": "失忆|记忆|身份之谜|冒名顶替",
    "虚拟现实与意识": "虚拟现实|虚拟世界|平行宇宙|平行世界",
    "毒品与犯罪组织": "贩毒|毒枭|毒品|犯罪团伙|黑帮|洗钱|黑手党",
    "犯罪调查": "侦探|刑警|警察|调查案件|连环杀|谋杀案|凶杀案|法医",
    "复仇与追逃": "复仇|报仇|追杀|追捕|逃犯|刺客",
    "龙与奇幻生物": "巨龙|恶龙|飞龙|魔兽|神兽",
    "魔法与元素能力": "魔法|巫师|超能力|法术",
    "英雄与成长冒险": "英雄|拯救世界|冒险",
    "战争与抵抗": "战争|抗战|侵略|入侵|起义|军队|战场",
    "伙伴与团队": "友谊|伙伴|好友|队友",
    "时间旅行": "时空穿梭|穿越时空|时间旅行|时间循环|时光机|回到过去",
    "太空与外星文明": "太空|外星|宇航员|航天员|宇宙飞船|星系",
    "机器人与人工智能": "机器人|人工智能|仿生人",
    "末日与生存": "世界末日|幸存者|丧尸|末世|求生",
    "青春与校园": "校园|高中生|大学生|同学|青春期",
    "恋爱与亲密关系": "爱情|恋人|相爱|恋爱|夫妻|婚姻|婚礼|离婚",
    "体育与竞技": "球赛|运动员|篮球|足球|棒球|拳击|锦标赛|冠军",
    "音乐与舞台": "音乐|歌手|歌唱|乐队|演唱会|舞蹈",
    "历史与王权": "皇帝|王国|国王|王位|宫廷|王朝|中世纪|公主",
    "医疗与疾病": "医疗|病人|医院|医生|癌症|绝症",
    "家庭与亲情": "家庭|父母|母亲|父亲|家人|兄弟|姐妹",
}


def motifs(text, genres):
    # Aspirations such as "dreams of becoming a singer" are poor matches for Inception.
    text = re.sub(
        r"\b(?:pop star|american|lifelong|childhood|wildest|biggest) dreams?\b|\bdream(?:s|ing)? of [^.!?]*|\b(?:girl|boy|man|woman) of (?:his|her|their) dreams\b",
        "",
        text,
        flags=re.IGNORECASE,
    )
    found = {name for name, pattern in PATTERNS.items() if pattern.search(text)}
    if (
        not re.search(
            r"\b(subconscious|unconscious|lucid|dreaming|sleep|dream world|recurring nightmares?|nightmares? (?:about|of)|trapped in (?:a |the )?dream)\b",
            text,
            re.IGNORECASE,
        )
        or not set(genres) & {"scifi", "horror", "fantasy"}
        and not re.search(
            r"\b(subconscious|unconscious|lucid|dreaming|sleep)\b", text, re.IGNORECASE
        )
    ):
        found.discard("梦境与潜意识")
    if re.search("[一-龥]", text):
        found.update(key for key, pattern in ZH_PATTERNS.items() if re.search(pattern, text))
    return sorted(found)


def intensity(r):
    """A filter hint, not a content rating. A genre exclusion always takes precedence."""
    g = set(r["genres"])
    if (
        r["title"]
        in {
            "The Shining",
            "The Conjuring",
            "It",
            "Get Out",
            "Hereditary",
            "The Ring",
            "The Exorcist",
            "The Grudge",
            "Saw",
        }
        and "horror" in g
    ):
        return 3
    if "horror" in g:
        return 2 if g & {"comedy", "family"} else 3
    if r["title"] in {
        "Spirited Away",
        "Coraline",
        "Monster House",
        "The Nightmare Before Christmas",
    } or r.get("series", "").startswith("Harry Potter"):
        return 2 if r["title"] in {"Coraline", "Monster House"} else 1
    text = r["synopsis"] + " " + (r.get("zh_plot") or "")
    if re.search(
        r"\b(?:haunted house|zombies?|exorcism|demonic|paranormal|horror|evil spirit|terrifying creature|ghosts?|possessed by)\b|闹鬼|惊悚|恐怖|恶灵|丧尸|厉鬼",
        text,
        re.I,
    ):
        return 1 if "family" in g else 2
    if re.search(
        r"\b(?:creepy|sinister|nightmares?|spooky|eerie|haunting|supernatural|monsters?|vampires?)\b|诡异|阴森|噩梦|阴魂|怪物",
        text,
        re.I,
    ):
        return 1
    return 0


def preview(s, n):
    text = " ".join((s or "").split())
    if len(text) <= n:
        return text
    return text[:n].rstrip() + "…"


def build(raw, aliases, translations):
    docs = [collections.Counter(terms(r["synopsis"])) for r in raw]
    df = collections.Counter(t for d in docs for t in d)
    co = collections.defaultdict(collections.Counter)
    rows = []
    for r, desc in zip(raw, docs):
        wid = r["work_id"]
        genres = sorted(g for g in r["genres"] if not (wid == "jw_tm92641" and g == "music"))
        keys = sorted(
            desc,
            key=lambda t: (-(1 + math.log(desc[t])) * math.log((len(raw) + 1) / (df[t] + 1)), t),
        )[:6]
        summary = r["synopsis"]
        if r.get("zh_plot") and r["zh_plot"] != summary:
            summary += "\n" + r["zh_plot"]
        tags = motifs(summary, genres)
        vec = desc.copy()
        for t in terms(r["title"]):
            vec[t] += 1.5
        for t in keys:
            vec[t] += 3
            co[t].update(b for b in keys if b != t)
        for t in genres + tags:
            vec["tag:" + t] += 2.5
        base = {**{g: 1 for g in genres}, **{t: 1.2 for t in keys}, **{m: 1 for m in tags}}
        for people in r.get("people", {}).values():
            for person in people:
                base["person:" + person] = 0.6
        row = {
            k: r[k]
            for k in (
                "title",
                "work_id",
                "year",
                "category",
                "imdb_score",
                "imdb_votes",
                "tmdb_score",
                "region",
            )
        }
        row.update(
            zh=r.get("zh")
            or translations.get(wid, {}).get("title_zh")
            or next(iter(aliases.get(wid, [])), r["title"]),
            aliases=r.get("aliases") or aliases.get(wid, []),
            description=preview(r["synopsis"], 380),
            description_zh=preview(
                r.get("zh_plot") or translations.get(wid, {}).get("synopsis_zh"), 200
            ),
            series=r.get("series", ""),
            cover=r.get("cover", ""),
            horror=intensity(r),
            pop=r.get("pop", 0),
            douban_score=r.get("douban_score"),
            genres=genres,
            tags=tags,
            keys=keys,
            baseline=base,
            vector=dict(vec),
        )
        rows.append(row)
    for row in rows:
        for term in row["keys"]:
            for word, n in co[term].most_common(2):
                if n >= 3:
                    row["vector"].setdefault(word, 0.5)
    # Keep only coordinates shared by at least two works, but normalize before pruning.
    for field in ("baseline", "vector"):
        freq = collections.Counter(t for row in rows for t in row[field])
        vocab = {word: i for i, word in enumerate(sorted(freq)) if freq[word] > 1}
        for row in rows:
            vals = {
                k: (v if field == "baseline" else 1 + math.log(v))
                * (1 + math.log((len(raw) + 1) / (freq[k] + 1)))
                for k, v in row[field].items()
            }
            norm = math.sqrt(sum(v * v for v in vals.values())) or 1
            row[field] = [[vocab[k], round(vals[k] / norm, 7)] for k in sorted(vals) if k in vocab]
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog", type=Path)
    ap.add_argument("--aliases", type=Path)
    ap.add_argument("--translations", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/index.json.gz"))
    args = ap.parse_args()
    aliases = json.loads(args.aliases.read_text("utf8")) if args.aliases else {}
    localized = (
        json.loads(args.translations.read_text("utf8").split("=", 1)[-1].strip().rstrip(";"))[
            "works"
        ]
        if args.translations
        else {}
    )
    rows = build(json.loads(args.catalog.read_text("utf8")), aliases, localized)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_bytes(
        gzip.compress(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    )
    print(len(rows), "works indexed")
