"""Local accounts, persistent marks and expiring sessions."""

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from contextlib import closing

from library import WEIGHTS

TTL = 30 * 86400


def valid_marks(marks, cards):
    if not isinstance(marks, dict):
        raise ValueError
    out = {}
    for k, flags in marks.items():
        if not isinstance(flags, list) or any(x not in WEIGHTS for x in flags):
            raise ValueError
        if k in cards and flags:
            out[k] = sorted(set(flags))
    return out


class Accounts:
    def __init__(self, path):
        self.path = path

    def connect(self):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        db = sqlite3.connect(self.path)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, digest BLOB);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,name TEXT,expires INTEGER);
        CREATE TABLE IF NOT EXISTS marks(name TEXT,work TEXT,flags TEXT, PRIMARY KEY(name,work));
        """)
        return db

    def handle(self, action, body, token, cards):
        with closing(self.connect()) as db, db:
            now = int(time.time())
            user = db.execute(
                "SELECT name FROM sessions WHERE token=? AND expires>?", (token, now)
            ).fetchone()
            name = user[0] if user else ""
            cookie = None
            if action in ("login", "register"):
                name = body["name"].strip()
                password = body["password"]
                if not 2 <= len(name) <= 24 or not 8 <= len(password) <= 128:
                    raise ValueError("用户名需 2–24 个字符，密码需 8–128 个字符。")
                row = db.execute("SELECT salt,digest FROM users WHERE name=?", (name,)).fetchone()
                salt = row[0] if row else secrets.token_bytes(16)
                digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)
                if action == "register":
                    if row:
                        raise ValueError("用户名已存在。")
                    db.execute("INSERT INTO users VALUES (?,?,?)", (name, salt, digest))
                elif not row or not hmac.compare_digest(row[1], digest):
                    raise ValueError("用户名或密码有误。")
                cookie = secrets.token_urlsafe(32)
                db.execute("DELETE FROM sessions WHERE expires<=? OR token=?", (now, token))
                db.execute("INSERT INTO sessions VALUES (?,?,?)", (cookie, name, now + TTL))
            elif action == "logout":
                db.execute("DELETE FROM sessions WHERE token=?", (token,))
                return {"name": "", "marks": {}}, ""
            elif action == "mark":
                if not name or name != body.get("name"):
                    raise ValueError("请刷新页面后重新登录。")
                key = body["key"]
                if key not in cards:
                    raise ValueError
                flags = valid_marks({key: body["flags"]}, cards).get(key)
                if flags:
                    db.execute(
                        "INSERT OR REPLACE INTO marks VALUES (?,?,?)",
                        (name, key, json.dumps(flags)),
                    )
                else:
                    db.execute("DELETE FROM marks WHERE name=? AND work=?", (name, key))
            elif action != "me":
                raise ValueError
            marks = {
                k: json.loads(flags)
                for k, flags in db.execute("SELECT work,flags FROM marks WHERE name=?", (name,))
                if k in cards
            }
            return {"name": name, "marks": marks}, cookie
