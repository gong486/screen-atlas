"""Integration checks for the discovery service, shared feedback and public routes."""

import json
import os
import tempfile
import time
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults

from discovery import daily, related
from server import Application
from signals import aggregate, personal, profile


class DiscoveryService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.local = Application(cls.folder / "test.db")
        cls.addClassCleanup(cls.local.jobs.close)
        cls.c = cls.local.catalog
        cls.key = "jw_tm92641"
        cls.blank = {"boosts": {}, "ratings": {}, "links": {}}

    def test_daily(self):
        def titles(date):
            response = daily(self.c, {}, {}, {}, profile(self.c.cards, {}, {})[1], self.blank, date)
            items = response["daily"]
            self.assertEqual(len(items), 6)
            self.assertEqual(len({r["work"]["category"] for r in items}), 4)
            self.assertEqual(len(response["channels"]), 3)
            ids = set()
            for r in items + [e for shelf in response["channels"] for e in shelf["items"]]:
                key = r["work"]["series"] or r["work"]["work_id"]
                self.assertNotIn(key, ids)
                ids.add(key)
                self.assertTrue(r["reason"] and r["reason_en"])
            return [r["work"]["work_id"] for r in items]

        self.assertEqual(titles("day1"), titles("day1"))
        self.assertNotEqual(titles("day1"), titles("day2"))

    def test_filtered_home(self):
        q = {"genre": "animation", "fear": "0", "deny": ["crime", "horror"]}
        result = daily(self.c, q, {}, {}, profile(self.c.cards, {}, {})[1], self.blank)
        self.assertEqual(len(result["daily"]), 6)
        for entry in result["daily"]:
            w = entry["work"]
            self.assertIn("animation", w["genres"])
            self.assertNotIn("crime", w["genres"])
            self.assertEqual(w["horror"], 0)

    def test_story_filter(self):
        def match(x):
            q = {"id": self.key, "anchor": "梦境与潜意识", "deny": ["horror"], "x": x}
            titles = [e["work"] for e in related(self.c, q, {}, {}, self.blank)["items"]]
            self.assertTrue(titles)
            for w in titles:
                self.assertNotIn("horror", w["genres"])
                self.assertIn(q["anchor"], w["tags"])
                self.assertNotEqual(self.key, w["work_id"])
            return titles

        self.assertNotEqual(match(0), match(1))
        with self.assertRaises(ValueError):
            match(2)

    def test_shared_threshold_and_withdrawal(self):
        a = self.local.accounts
        with closing(a.connect()) as db:
            for n in range(3):
                name = f"contributor{n}"
                db.execute("INSERT INTO users(name,consent) VALUES (?,1)", (name,))
                for k in (self.key, "jw_ts4"):
                    db.execute(
                        "INSERT INTO marks(name,work,flags) VALUES (?,?,'[\"like\"]')", (name, k)
                    )
                if n == 1:
                    self.assertEqual(aggregate(db)["links"], {})
            self.assertGreater(aggregate(db)["links"][self.key]["jw_ts4"], 0)
            db.execute("UPDATE users SET consent=0 WHERE name=?", (name,))
            self.assertEqual(aggregate(db)["links"], {})
            db.execute(
                "INSERT INTO comments(name,work,text,rating,created) VALUES (?,?,?,5,1)",
                (name, self.key, "ok"),
            )
            self.assertGreater(aggregate(db)["ratings"][self.key], 0)
            self.assertGreater(personal(db, name)[self.key], 0)
            db.execute("UPDATE comments SET hidden=1")
            self.assertEqual(aggregate(db)["ratings"], {})
            self.assertEqual(personal(db, name), {})
            db.rollback()

    def test_automatic_refresh(self):
        app = self.local
        me, cookie = app.accounts.handle(
            "register", {"name": "reader", "password": "temporary-pass"}, "", self.c.cards
        )
        app.post("comment", {"key": self.key, "text": "Good", "rating": 5}, cookie, "local")
        until = time.monotonic() + 6
        while self.key not in app.jobs.snapshot["ratings"] and time.monotonic() < until:
            time.sleep(0.05)
        self.assertGreater(app.jobs.snapshot["ratings"][self.key], 0)
        self.assertNotIn("study", app.meta)
        with self.assertRaises(ValueError):
            app.accounts.handle("admin", {}, cookie, self.c.cards)

    def test_production_requires_mail(self):
        with patch.dict(os.environ, {"ATLAS_DEV_CODES": "1"}, clear=True):
            with self.assertRaises(RuntimeError):
                Application(
                    self.folder / "unconfigured.db", origin="https://example.org", catalog=self.c
                )

    def test_public_origin_and_access(self):
        with patch.dict(
            os.environ,
            {
                "ATLAS_SMTP_HOST": "smtp.invalid",
                "ATLAS_SMTP_FROM": "test@example.org",
                "ATLAS_CODE_SECRET": "x" * 40,
            },
            clear=True,
        ):
            app = Application(
                self.folder / "public.db", origin="https://example.org", catalog=self.c
            )
        self.addCleanup(app.jobs.close)

        def send(path, body=None, origin="https://example.org"):
            enc = json.dumps(body).encode()
            env = dict(
                PATH_INFO=path,
                REQUEST_METHOD="GET" if body is None else "POST",
                HTTP_HOST="example.org",
                REMOTE_ADDR="127.0.0.1",
                HTTP_ORIGIN=origin,
                CONTENT_TYPE="application/json",
                CONTENT_LENGTH=str(len(enc)),
            )
            setup_testing_defaults(env)
            env["wsgi.input"] = BytesIO(enc)
            state = []
            data = b"".join(
                app(env, lambda code, headers: state.extend([int(code[:3]), dict(headers)]))
            )
            return *state, data

        self.assertEqual(send("/api/me", {}, "https://wrong.example")[0], 403)
        self.assertEqual(send("/api/admin", {})[0], 400)
        self.assertIn(b"/title/jw_tm92641", send("/sitemap.xml")[2])
        self.assertIn("盗梦空间".encode(), send("/title/jw_tm92641")[2])
        self.assertEqual(send("/title/jw_tm0")[0], 404)
        self.assertEqual(send("/local/accounts.sqlite3")[0], 404)
        self.assertIn("Secure", send("/api/logout", {})[1]["Set-Cookie"])
        self.assertTrue(json.loads(send("/api/me", {})[2])["auth"]["requireEmail"])
