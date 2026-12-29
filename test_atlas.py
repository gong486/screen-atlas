import json
import threading
import unittest
from collections import Counter
from urllib.error import HTTPError
from urllib.request import urlopen

from benchmark import run
from engine import MODES, ROOT, Catalog
from features import motifs
from server import create


class Recommendations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Catalog()
        cls.seed = "jw_tm92641"

    def test_catalog(self):
        self.assertEqual(
            Counter(w["category"] for w in self.c.cards.values()),
            {"真人电影": 21082, "真人剧集": 11677, "动画电影": 4385, "动画剧集": 4696},
        )
        for w in self.c.cards.values():
            self.assertTrue(w["description"] or w["description_zh"])
            self.assertNotIn("people", w)

    def test_aliases(self):
        for query in ("盗梦空间", "inception", " InCePtion "):
            self.assertEqual(self.c.search(query)["items"][0]["work_id"], self.seed)
        self.assertEqual(self.c.search("---")["total"], 0)

    def test_display_languages(self):
        for w in self.c.cards.values():
            self.assertRegex(w["zh"], "[一-鿿]")
            self.assertNotRegex(w["zh"], r"维基百科|原始内容存档|维基文库|[{}]")
            self.assertTrue(w["title"].strip())
            self.assertNotRegex(w["title"], "[一-鿿ぁ-ヺ가-힣]")
            if w["series"]:
                self.assertRegex(w["series_zh"], "[一-鿿]")
                self.assertNotRegex(w["series_en"], "[一-鿿ぁ-ヺ가-힣]")
            for field in ("alternate", "still"):
                if field in w:
                    self.assertRegex(w[field], r"^https://(image[.]tmdb[.]org|images[.]metahub[.]space)/")
                    self.assertNotEqual(w[field], w["cover"])

    def test_localized_search(self):
        for query in ("哪吒之魔童闹海", "哪吒2", "Ne Zha 2"):
            item = self.c.search(query)["items"][0]
            self.assertEqual(item["work_id"], "jw_db34780991")
            self.assertEqual(item["title"], "Ne Zha 2")
            self.assertNotIn("doubanio", item["cover"])
        self.assertEqual(self.c.cards["jw_db36151692"]["title"], "The Pig, the Snake and the Pigeon")

    def test_motifs(self):
        self.assertNotIn("梦境与潜意识", motifs("A boy dreams of becoming a musician.", ["music"]))
        self.assertIn("梦境与潜意识", motifs("A thief infiltrates the subconscious.", ["scifi"]))

    def test_lanes(self):
        for mode in MODES:
            for seed in (self.seed, "jw_ts4", "jw_tm134967", "jw_ts3371"):
                lanes = self.c.rank(seed, mode=mode)
                ids = {seed}
                for lane, row in lanes.items():
                    self.assertEqual(len(row["items"]), 5)
                    for item in row["items"]:
                        w = item["work"]
                        self.assertEqual(
                            lane == "same", w["category"] == self.c.cards[seed]["category"]
                        )
                        self.assertNotIn(w["work_id"], ids)
                        ids.add(w["work_id"])

    def test_filters_apply_to_all_modes(self):
        for mode in MODES:
            old = self.c.rank(self.seed, mode=mode)
            exclude = {r["work"]["work_id"] for group in old.values() for r in group["items"]}
            new = self.c.rank(self.seed, mode=mode, minimum=7, avoid=True, exclude=exclude, k=3)
            for group in new.values():
                self.assertEqual(len(group["items"]), 3)
                for r in group["items"]:
                    w = r["work"]
                    self.assertNotIn("horror", w["genres"])
                    self.assertGreaterEqual(w["rating"], 7)
                    self.assertNotIn(w["work_id"], exclude)

    def test_pair(self):
        second = "jw_ts4"
        results = self.c.rank(self.seed, second)
        for group in results.values():
            self.assertTrue(group["items"])
            for row in group["items"]:
                wid = row["work"]["work_id"]
                self.assertNotIn(wid, (self.seed, second))
                self.assertEqual(len(row["cues"]), 2)
                a, b = [self.c.candidates(k, "discovery")[wid] for k in (self.seed, second)]
                self.assertAlmostEqual(2 * a * b / (a + b), row["relevance"], places=4)

    def test_exploration(self):
        def ids(x):
            return [
                r["work"]["work_id"]
                for group in self.c.rank(self.seed, x=x).values()
                for r in group["items"]
            ]

        self.assertEqual(ids(0.5), ids(0.5))
        self.assertNotEqual(ids(0), ids(1))

    def test_report(self):
        self.assertEqual(run(self.c), json.loads((ROOT / "data/benchmark.json").read_text("utf8")))


class LocalAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.app = create(0, database=Path(tmp.name) / "temp.db")
        cls.url = f"http://127.0.0.1:{cls.app.server_port}"
        threading.Thread(target=cls.app.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.app.server_close()

    def test_search(self):
        with urlopen(self.url + "/api/search?q=Inception", timeout=4) as res:
            self.assertEqual(json.load(res)["items"][0]["title"], "Inception")

    def test_invalid_queries(self):
        for query, code in [
            ("id=unknown", 404),
            ("id=jw_ts4&x=nan", 400),
            ("id=jw_ts4&second=jw_ts4", 400),
            ("id=jw_ts4&mode=unknown", 400),
            ("id=jw_ts4&k=50", 400),
        ]:
            with self.assertRaises(HTTPError) as cm:
                urlopen(self.url + "/api/recommend?" + query, timeout=4)
            self.assertEqual(cm.exception.code, code)


if __name__ == "__main__":
    unittest.main()
