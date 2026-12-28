"""Use temporary SQLite files. The mail test double never contacts a real recipient."""

import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from accounts import CODE_TTL, TTL, Accounts, send_code

CARDS = {"jw_tm1": {}, "jw_tm2": {}}
A = {"name": "viewer-1", "password": "test-only-local"}
B = {"name": "viewer-2", "password": "test-only-local"}
EMAIL = "viewer@example.org"
SMTP = {
    "ATLAS_CODE_SECRET": "x" * 32,
    "ATLAS_SMTP_HOST": "smtp.example.org",
    "ATLAS_SMTP_FROM": "test@example.org",
    "ATLAS_SMTP_USER": "test",
    "ATLAS_SMTP_PASSWORD": "local-test",
}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dbpath = Path(tmp.name) / "accounts.sqlite3"
        env = patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for k in list(os.environ):
            if k.startswith("ATLAS_"):
                del os.environ[k]
        self.now = 1_800_000_000
        clock = patch("accounts.time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.s = Accounts(self.dbpath)

    def call(self, action, token="", **kw):
        return self.s.handle(action, kw, token, CARDS)

    def query(self, sql):
        with closing(self.s.connect()) as db:
            return db.execute(sql).fetchall()


class Community(Base):
    def test_migration_and_session(self):
        legacy = self.dbpath.parent / "legacy.sqlite3"
        with closing(sqlite3.connect(legacy)) as db, db:
            db.executescript("""
            CREATE TABLE users(name TEXT PRIMARY KEY,salt BLOB,digest BLOB);
            CREATE TABLE marks(name TEXT,work TEXT,flags TEXT,PRIMARY KEY(name,work));
            INSERT INTO users VALUES('alice',NULL,NULL);
            INSERT INTO marks VALUES('alice','jw_tm1','["like"]');
            """)
        self.s = Accounts(legacy)
        self.assertEqual(self.query("SELECT name,consent,admin FROM users"), [("alice", 0, 0)])
        self.assertEqual(self.query("SELECT flags,updated FROM marks"), [('["like"]', 0)])
        _, auth = self.call("register", **A)
        self.assertNotEqual(self.query("SELECT token FROM sessions")[0][0], auth)
        self.now += TTL + 1
        self.assertFalse(self.call("me", auth)[0]["name"])
        self.s.cleanup()
        self.assertEqual(self.query("SELECT * FROM sessions"), [])

    def test_account_and_consent(self):
        state, auth = self.call("register", **A, admin=True)
        self.assertFalse(state["admin"])
        self.assertFalse(state["profile"]["consent"])
        self.call("view", auth, key="jw_tm1")
        self.assertEqual(self.query("SELECT * FROM views"), [])
        profile = self.call(
            "profile",
            auth,
            avatar="星",
            nickname="蓝色星球",
            bio="喜欢纪录片",
            consent=True,
            admin=True,
        )[0]
        self.assertFalse(profile["admin"])
        self.assertEqual(profile["profile"]["nickname"], "蓝色星球")
        self.call("view", auth, key="jw_tm1")
        self.call("view", auth, key="jw_tm1")
        self.assertEqual(self.query("SELECT visits FROM views"), [(1,)])
        self.now += 3600
        self.call("view", auth, key="jw_tm1")
        self.assertEqual(self.query("SELECT visits FROM views"), [(2,)])
        self.call("profile", auth, consent=False)
        self.assertEqual(self.query("SELECT * FROM views"), [])
        with self.assertRaises(ValueError):
            self.call("profile", auth, consent="false")
        with self.assertRaises(ValueError):
            self.call("admin", auth)

    def test_collections_are_private(self):
        _, a = self.call("register", **A)
        _, b = self.call("register", **B)
        i = self.call("list_create", a, title="春天", description="四月")[0]["lists"][0]["id"]
        j = self.call("list_create", a, title="冬天")[0]["lists"][0]["id"]
        self.call("list_item", a, id=i, key="jw_tm1", add=True)
        self.call("list_item", a, id=i, key="jw_tm1", add=True)
        out = self.call("list_edit", a, id=i, title="春夏")[0]["lists"][-1]
        self.assertEqual(out, dict(id=i, title="春夏", description="四月", items=["jw_tm1"]))
        self.assertFalse(self.call("me", b)[0]["lists"])
        with self.assertRaises(ValueError):
            self.call("list_item", b, id=i, key="jw_tm2", add=True)
        with self.assertRaises(ValueError):
            self.call("list_delete", b, id=i)
        self.call("list_item", a, id=j, key="jw_tm1", add=True)
        self.call("list_item", a, id=j, key="jw_tm1", add=False)
        self.call("list_delete", a, id=i)
        self.assertEqual(self.query("SELECT * FROM list_items"), [])

    def test_comments_and_moderation(self):
        _, a = self.call("register", **A)
        _, b = self.call("register", **B)
        with self.assertRaises(ValueError):
            self.call("comment", key="jw_tm1", text="匿名", rating=1)
        with self.assertRaises(ValueError):
            self.call("comment", a, key="jw_tm1", text="评分", rating=6)
        self.call("comment", a, key="jw_tm1", text="还不错", rating=4)
        i = self.call("comment", a, key="jw_tm1", text="二刷", rating=5)[0]["mine"]["id"]
        self.call("comment", b, key="jw_tm1", text="一般", rating=2)
        public = self.call("comments", key="jw_tm1")[0]
        self.assertEqual((public["count"], public["average"]), (2, 3.5))
        self.assertIsNone(public["mine"])
        self.assertNotIn("email", public["comments"][0])
        with self.assertRaises(ValueError):
            self.call("comment_delete", b, key="jw_tm1", id=i)
        with self.assertRaises(ValueError):
            self.call("moderate", b, id=i, hidden=True)
        self.s.set_admin(B["name"], True)
        self.assertFalse(self.call("me", b)[0]["name"])
        _, b = self.call("login", **B)
        self.assertEqual(self.call("moderate", b, id=i, hidden=True)[0]["hidden"], 1)
        self.call("comment", a, key="jw_tm1", text="修改", rating=3)
        self.assertEqual(self.call("comments", key="jw_tm1")[0]["average"], 2)
        self.call("moderate", b, id=i, hidden=False)
        self.call("comment_delete", a, id=i, key="jw_tm1")
        self.assertEqual(self.call("admin", b)[0]["total"], 1)


class Verification(Base):
    def use_smtp(self):
        os.environ.update(SMTP)
        self.s = Accounts(self.dbpath, public=True)
        sender = patch("accounts.send_code")
        self.mail = sender.start()
        self.addCleanup(sender.stop)

    def code(self, purpose, token=""):
        response = self.call("code", token, email=EMAIL, purpose=purpose)[0]
        self.assertEqual(response, {"ok": True, "retry": 60})
        code = self.mail.call_args.args[-1]
        self.assertRegex(code, r"^[0-9]{6}$")
        return code

    def test_console_disabled_by_default_and_web(self):
        with self.assertRaises(ValueError):
            self.call("code", email=EMAIL, purpose="login")
        os.environ["ATLAS_DEV_CODES"] = "1"
        self.s = Accounts(self.dbpath)
        with patch("builtins.print") as console:
            result = self.call("code", email=EMAIL, purpose="register")[0]
        self.assertNotIn("code", result)
        code = console.call_args.args[0].split()[-1]
        self.call("register", **A, email=EMAIL, code=code)
        with self.assertRaises(RuntimeError):
            Accounts(self.dbpath, public=True)
        self.use_smtp()
        self.assertEqual(self.s.auth["mail"], "smtp")
        with self.assertRaises(ValueError):
            self.call("login", **A)

    def test_public_login_and_privilege(self):
        self.use_smtp()
        with self.assertRaises(ValueError):
            self.call("register", **A)
        code = self.code("register")
        with self.assertRaises(ValueError):
            self.call("email_login", email=EMAIL, code=code)
        _, token = self.call("register", **A, email=EMAIL, code=code)
        self.assertTrue(self.call("me", token)[0]["name"])
        self.assertFalse(Accounts(self.dbpath).handle("me", {}, token, CARDS)[0]["name"])
        self.s.set_admin(A["name"], True)
        with self.assertRaises(ValueError):
            self.call("login", **A)
        self.now += 60
        code = self.code("login")
        state, auth = self.call("email_login", email=EMAIL, code=code)
        self.assertTrue(state["admin"])
        self.assertEqual(self.call("admin", auth)[0]["users"], 1)
        with self.assertRaises(ValueError):
            self.call("email_login", email=EMAIL, code=code)
        self.s.set_admin(A["name"], False)
        with self.assertRaises(ValueError):
            self.call("admin", auth)

    def test_expiry_limits_and_failed_delivery(self):
        self.use_smtp()
        code = self.code("register")
        with self.assertRaises(ValueError):
            self.code("register")
        for _ in range(5):
            with self.assertRaises(ValueError):
                self.call("register", **A, email=EMAIL, code=f"{(int(code) + 1) % 1000000:06d}")
        with self.assertRaises(ValueError):
            self.call("register", **A, email=EMAIL, code=code)
        self.now += 60
        code = self.code("register")
        self.now += CODE_TTL
        with self.assertRaises(ValueError):
            self.call("register", **A, email=EMAIL, code=code)
        self.s.cleanup()
        self.mail.side_effect = OSError("simulated failure")
        with self.assertRaises(ValueError):
            self.code("register")
        self.assertEqual(self.query("SELECT * FROM codes"), [])

    def test_bind_is_account_specific(self):
        os.environ.update(SMTP)
        self.s = Accounts(self.dbpath)
        _, a = self.call("register", **A)
        _, b = self.call("register", **B)
        with patch("accounts.send_code") as self.mail:
            code = self.code("bind", a)
        with self.assertRaises(ValueError):
            self.call("bind", b, email=EMAIL, code=code)
        self.assertEqual(self.call("bind", a, email=EMAIL, code=code)[0]["profile"]["email"], EMAIL)

    def test_smtp_modes(self):
        os.environ.update(SMTP)
        with patch("smtplib.SMTP_SSL") as smtp:
            send_code(EMAIL, "register", "012345")
            client = smtp.return_value.__enter__.return_value
            client.login.assert_called_once()
            message = client.send_message.call_args.args[0]
            self.assertEqual(message["To"], EMAIL)
            self.assertIn("012345", message.get_content())
        os.environ["ATLAS_SMTP_PORT"] = "587"
        with patch("smtplib.SMTP") as smtp:
            send_code(EMAIL, "login", "012345")
            client = smtp.return_value.__enter__.return_value
            client.starttls.assert_called_once()
            client.send_message.assert_called_once()
