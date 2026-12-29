import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from accounts import Accounts
from engine import Catalog
from library import affinity, browse, preferences


class Discovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Catalog()

    def test_day_and_pagination(self):
        first = browse(self.c, {}, {})["items"]
        second = browse(self.c, {"offset": 24}, {})["items"]
        self.assertEqual(set(Counter(w["category"] for w in first).values()), {6})
        self.assertTrue(all(w["poster"] for w in first))
        self.assertEqual(len({w["series"] or w["work_id"] for w in first + second}), 48)

    def test_bilingual_results_and_local_covers(self):
        self.assertEqual(browse(self.c, {"q": "。。。"}, {})["total"], 0)
        hits = browse(self.c, {"q": "好东西"}, {})["items"]
        self.assertEqual(sum(w["zh"] == "好东西" for w in hits), 1)
        self.assertEqual(hits[0]["title"], "Her Story")
        local = browse(self.c, {"localArt": True, "sort": "year"}, {})["items"]
        self.assertTrue(local and all(w["poster"] for w in local))

    def test_franchise_and_filters(self):
        series = browse(self.c, {"q": "哈利波特"}, {})["items"][0]
        self.assertEqual(series["size"], 8)
        part = browse(self.c, {"q": "哈利波特3"}, {})["items"][0]
        self.assertEqual(part["year"], 2004)
        films = browse(self.c, {"group": series["series"], "from": "2004", "to": "2007"}, {})[
            "items"
        ]
        self.assertEqual([w["year"] for w in films], [2004, 2005, 2007])
        self.assertFalse(browse(self.c, {"group": series["series"], "fear": "0"}, {})["items"])

    def test_intensity_and_exclusions(self):
        for level in range(4):
            rows = browse(self.c, {"fear": str(level)}, {})["items"]
            self.assertTrue(rows)
            self.assertEqual({w["horror"] for w in rows}, {level})
        q = {"deny": ["comedy", "crime"], "fear": "avoid", "min": "6", "from": 1990, "to": 2024}
        marks = {"jw_tm92641": ["seen"], "jw_ts4": ["skip"]}
        for seed in ("", "jw_tm134967"):
            results = browse(self.c, dict(q, seed=seed, hide=True), marks)
            rows = (
                [i["work"] for lane in results["lanes"].values() for i in lane["items"]]
                if seed
                else results["items"]
            )
            self.assertTrue(rows)
            for w in rows:
                self.assertFalse(set(w["genres"]) & {"comedy", "crime", "horror"})
                self.assertNotIn(w["work_id"], marks)
                self.assertGreaterEqual(w["rating"], 6)
                self.assertTrue(1990 <= w["year"] <= 2024)

    def test_mark_strength_and_ranking(self):
        key = "jw_tm92641"
        values = [
            affinity(self.c.cards[key], preferences(self.c.cards, {key: [flag]}))
            for flag in ["skip", "seen", "want", "like"]
        ]
        self.assertTrue(values[0] < 0 < values[1] < values[2] < values[3])

        def feed(mark):
            return [
                w["work_id"]
                for w in browse(self.c, {"category": "真人电影", "hide": True}, {key: [mark]})[
                    "items"
                ]
            ]

        self.assertNotEqual(feed("seen"), feed("skip"))
        self.assertNotIn(key, feed("seen"))

    def test_private_libraries(self):
        with TemporaryDirectory() as folder:
            accounts = Accounts(Path(folder) / "test.sqlite3")

            def request(action, token="", **kw):
                return accounts.handle(action, kw, token, self.c.cards)

            a = {"name": "user-a", "password": "test-only-password"}
            _, token = request("register", **a)
            request("mark", token, name=a["name"], key="jw_tm92641", flags=["like", "seen"])
            _, b = request("register", name="user-b", password="another-test-password")
            self.assertEqual(request("me", b)[0]["marks"], {})
            request("logout", token)
            self.assertFalse(request("me", token)[0]["name"])
            with self.assertRaises(ValueError):
                request("login", name=a["name"], password="wrong-password")
            self.assertEqual(request("login", **a)[0]["marks"], {"jw_tm92641": ["like", "seen"]})
