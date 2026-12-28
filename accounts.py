"""Account access and verification for the single-host Screen Atlas service."""

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
from contextlib import closing
from email.message import EmailMessage
from pathlib import Path

import community
from library import WEIGHTS

TTL = 30 * 86400
CODE_TTL = 600
ACTIONS = community.ACTIONS | {
    "login",
    "logout",
    "register",
    "email_login",
    "code",
    "bind",
    "me",
    "mark",
}
AUTH_FAILED = "登录信息有误，请检查后重试。"
CODE_FAILED = "验证码无效或已过期，请重新获取。"
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, digest BLOB);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,name TEXT,expires INTEGER);
CREATE INDEX IF NOT EXISTS sessions_name ON sessions(name);
CREATE TABLE IF NOT EXISTS marks(name TEXT,work TEXT,flags TEXT, PRIMARY KEY(name,work));
CREATE TABLE IF NOT EXISTS codes(
    email TEXT,purpose TEXT,owner TEXT,digest BLOB,expires INTEGER,attempts INTEGER,nonce BLOB,
    PRIMARY KEY(email,purpose,owner)
);
CREATE TABLE IF NOT EXISTS limits(bucket TEXT PRIMARY KEY, start INTEGER NOT NULL,used INTEGER NOT NULL);
"""
# Upgrades for existing installs. Keep old IDs, password hashes and marks intact.
ADDED_COLUMNS = {
    "marks": {"updated": "INTEGER NOT NULL DEFAULT 0"},
    "users": {
        "email": "TEXT",
        "verified": "INTEGER NOT NULL DEFAULT 0",
        "nickname": "TEXT NOT NULL DEFAULT ''",
        "bio": "TEXT NOT NULL DEFAULT ''",
        "avatar": "TEXT NOT NULL DEFAULT ''",
        "consent": "INTEGER NOT NULL DEFAULT 0",
        "admin": "INTEGER NOT NULL DEFAULT 0",
    },
}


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


def address(raw):
    if not isinstance(raw, str):
        raise ValueError("请输入有效的邮箱地址。")
    value = raw.strip().lower()
    if (
        len(value) > 254
        or not re.fullmatch(r"[a-z0-9_+%-][a-z0-9_.+%-]{0,63}@[a-z0-9-]+(?:\.[a-z0-9-]+)+", value)
        or ".." in value
        or ".@" in value
    ):
        raise ValueError("请输入有效的邮箱地址。")
    return value


def send_code(email, purpose, code):
    """Deliver over authenticated TLS. A failed handshake never falls back to plain SMTP."""
    host = os.environ["ATLAS_SMTP_HOST"]
    port = int(os.environ.get("ATLAS_SMTP_PORT", "465"))
    sender = address(os.environ["ATLAS_SMTP_FROM"])
    username = os.environ.get("ATLAS_SMTP_USER")
    purpose_text = {"login": "登录", "register": "注册", "bind": "绑定邮箱"}[purpose]
    message = EmailMessage()
    message["Subject"] = f"Screen Atlas {purpose_text}验证码"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"你正在尝试{purpose_text}。\n\n验证码为 {code}，10 分钟内有效，仅可使用一次。"
        "\n\n如果这次操作不是你发起的，请忽略邮件。请勿向他人转发此验证码。"
    )
    context = ssl.create_default_context()
    client = (
        smtplib.SMTP_SSL(host, port, timeout=10, context=context)
        if port == 465
        else smtplib.SMTP(host, port, timeout=10)
    )
    with client as smtp:
        if port != 465:
            smtp.starttls(context=context)
        if username:
            smtp.login(username, os.environ["ATLAS_SMTP_PASSWORD"])
        smtp.send_message(message)


def throttle(db, bucket, now, span, maximum):
    key = hashlib.sha256(bucket.encode()).hexdigest()
    row = db.execute("SELECT start,used FROM limits WHERE bucket=?", (key,)).fetchone()
    if not row or now >= row[0] + span:
        db.execute("INSERT OR REPLACE INTO limits VALUES(?,?,1)", (key, now))
    elif row[1] >= maximum:
        raise ValueError("请求过于频繁，请稍后重试。")
    else:
        db.execute("UPDATE limits SET used=used+1 WHERE bucket=?", (key,))


def password_material(body):
    name = community.text(body["name"], 24, True)
    password = body["password"]
    if (
        len(name) < 2
        or not name.isprintable()
        or not isinstance(password, str)
        or not 8 <= len(password) <= 128
    ):
        raise ValueError("用户名需 2–24 个字符，密码需 8–128 个字符。")
    return name, password


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)


def token_hash(token, public):
    # Do not persist usable browser credentials. Local and web sessions are separate.
    return hashlib.sha256((("web:" if public else "local:") + token).encode()).hexdigest()


class Accounts:
    def __init__(self, path, public=False):
        self.path = Path(path)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        self.public = public
        self.mode = "off"
        if os.getenv("ATLAS_SMTP_HOST") and os.getenv("ATLAS_SMTP_FROM"):
            self.mode = "smtp"
        elif not public and os.getenv("ATLAS_DEV_CODES") == "1":
            self.mode = "console"
        key = os.getenv("ATLAS_CODE_SECRET", "").encode()
        if public and (len(key) < 32 or self.mode != "smtp"):
            raise RuntimeError(
                "Public mode needs ATLAS_CODE_SECRET (at least 32 characters), ATLAS_SMTP_HOST and ATLAS_SMTP_FROM."
            )
        if public:
            address(os.environ["ATLAS_SMTP_FROM"])
            port = int(os.getenv("ATLAS_SMTP_PORT", "465"))
            if not 1 <= port <= 65535:
                raise RuntimeError("Invalid ATLAS_SMTP_PORT.")
            if os.getenv("ATLAS_SMTP_USER") and not os.getenv("ATLAS_SMTP_PASSWORD"):
                raise RuntimeError("SMTP credentials are incomplete.")
        self.secret = key if len(key) >= 32 else secrets.token_bytes(32)
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA + community.SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            for table, columns in ADDED_COLUMNS.items():
                current = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                for column, definition in columns.items():
                    if column not in current:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users(email)")
            # Original installs stored token_urlsafe(32) values; expire these on migration.
            db.execute("DELETE FROM sessions WHERE length(token)<>64")
        self.cleanup()

    @property
    def auth(self):
        return {"requireEmail": self.public, "mail": self.mode}

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def cleanup(self):
        now = int(time.time())
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute("DELETE FROM codes WHERE expires<=?", (now,))
            db.execute("DELETE FROM limits WHERE start<=?", (now - 3600,))
            db.execute("DELETE FROM views WHERE updated<=?", (now - 90 * 86400,))

    def _code_digest(self, email, purpose, owner, nonce, code):
        data = json.dumps([self.mode, self.public, email, purpose, owner, code]).encode()
        return hmac.digest(self.secret, nonce + data, "sha256")

    def _send(self, db, body, name, client, now):
        if self.mode == "off":
            raise ValueError("当前服务未配置邮件发送。")
        purpose = body["purpose"]
        email = address(body["email"])
        if purpose not in ("bind", "login", "register"):
            raise ValueError
        if purpose == "bind":
            community.logged_in(name)
        owner = name if purpose == "bind" else ""
        throttle(db, "all-mail", now, 3600, 300)
        throttle(db, "send:" + client, now, 600, 15)
        throttle(db, "minute:" + email, now, 60, 1)
        throttle(db, "hour:" + email, now, 3600, 5)
        code = f"{secrets.randbelow(1000000):06d}"
        nonce = secrets.token_bytes(16)
        digest = self._code_digest(email, purpose, owner, nonce, code)
        db.execute(
            "INSERT OR REPLACE INTO codes VALUES(?,?,?,?,?,0,?)",
            (email, purpose, owner, digest, now + CODE_TTL, nonce),
        )
        # Do not hold the SQLite writer lock while connecting to the SMTP server.
        db.commit()
        try:
            if self.mode == "console":
                print(f"Screen Atlas | local {purpose} | {code}", flush=True)
            else:
                # Delivery and response are independent of whether the address already has an account.
                send_code(email, purpose, code)
        except (OSError, ValueError, KeyError, smtplib.SMTPException) as exc:
            db.execute("DELETE FROM codes WHERE nonce=?", (nonce,))
            db.commit()
            raise ValueError("邮件发送失败，请稍后重试或联系站点管理员。") from exc
        return {"ok": True, "retry": 60}

    def _verify(self, db, body, purpose, owner, now):
        email = address(body.get("email", ""))
        params = (email, purpose, owner)
        row = db.execute(
            "SELECT digest,expires,attempts,nonce FROM codes WHERE email=? AND purpose=? AND owner=?",
            params,
        ).fetchone()
        code = body.get("code")
        if not isinstance(code, str) or not re.fullmatch("[0-9]{6}", code):
            code = ""
        expected = self._code_digest(*params, row[3] if row else b"", code)
        if not row or row[1] <= now or row[2] >= 5 or not hmac.compare_digest(row[0], expected):
            if row:
                db.execute(
                    "UPDATE codes SET attempts=attempts+1 WHERE email=? AND purpose=? AND owner=?",
                    params,
                )
            db.commit()
            raise ValueError(CODE_FAILED)
        db.execute("DELETE FROM codes WHERE email=? AND purpose=? AND owner=?", params)
        # Consume this code even if a later uniqueness check rejects the request.
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        return email

    def _identity(self, db, token, now):
        if not token:
            return ""
        row = db.execute(
            """
            SELECT u.name,u.verified FROM sessions s JOIN users u ON u.name=s.name
            WHERE s.token=? AND s.expires>?""",
            (token_hash(token, self.public), now),
        ).fetchone()
        return row[0] if row and (not self.public or row[1]) else ""

    def _login(self, db, action, body, client, now):
        throttle(db, "auth:" + client, now, 600, 40)
        if action != "email_login":
            name, password = password_material(body)
            throttle(db, "pwd:" + name.casefold(), now, 600, 12)
        db.commit()
        if action == "email_login":
            db.execute("BEGIN IMMEDIATE")
            email = self._verify(db, body, "login", "", now)
            row = db.execute("SELECT name,verified FROM users WHERE email=?", (email,)).fetchone()
            if not row or (self.public and not row[1]):
                raise ValueError(AUTH_FAILED)
            return row[0]
        if action == "register":
            email = None
            if body.get("email") or self.public:
                db.execute("BEGIN IMMEDIATE")
                email = self._verify(db, body, "register", "", now)
                db.commit()
            salt = secrets.token_bytes(16)
            digest = password_hash(password, salt)
            try:
                db.execute(
                    "INSERT INTO users(name,salt,digest,email,verified) VALUES(?,?,?,?,?)",
                    (name, salt, digest, email, bool(email and self.mode == "smtp")),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("用户名或邮箱不可用，请更换或登录。") from exc
            return name
        row = db.execute("SELECT salt,digest FROM users WHERE name=?", (name,)).fetchone()
        digest = password_hash(password, row[0] if row else secrets.token_bytes(16))
        db.execute("BEGIN IMMEDIATE")
        account = db.execute(
            "SELECT digest,verified,admin FROM users WHERE name=?", (name,)
        ).fetchone()
        if (
            not account
            or not hmac.compare_digest(account[0], digest)
            or (self.public and (not account[1] or account[2]))
        ):
            raise ValueError(AUTH_FAILED)
        return name

    def _session(self, db, token, name, now):
        db.execute(
            "DELETE FROM sessions WHERE token=? OR expires<=?",
            (token_hash(token, self.public), now),
        )
        cookie = secrets.token_urlsafe(32)
        db.execute(
            "INSERT INTO sessions VALUES(?,?,?)", (token_hash(cookie, self.public), name, now + TTL)
        )
        return cookie

    def _state(self, db, name, cards):
        profile, admin = community.profile(db, name)
        marks = (
            {
                k: json.loads(flags)
                for k, flags in db.execute("SELECT work,flags FROM marks WHERE name=?", (name,))
                if k in cards
            }
            if name
            else {}
        )
        return dict(
            name=name,
            marks=marks,
            profile=profile,
            admin=admin,
            auth=self.auth,
            lists=community.lists(db, name, cards),
        )

    def handle(self, action, body, token, cards, client="local"):
        if action not in ACTIONS or not isinstance(body, dict):
            raise ValueError
        with closing(self.connect()) as db, db:
            db.execute("BEGIN" if action in ("me", "comments", "admin") else "BEGIN IMMEDIATE")
            now = int(time.time())
            name = self._identity(db, token, now)
            cookie = None
            if action == "code":
                return self._send(db, body, name, client, now), None
            if action in ("login", "register", "email_login"):
                name = self._login(db, action, body, client, now)
                cookie = self._session(db, token, name, now)
            elif action == "bind":
                community.logged_in(name)
                email = self._verify(db, body, "bind", name, now)
                if self._identity(db, token, now) != name:
                    raise ValueError("请重新登录。")
                try:
                    change = db.execute(
                        "UPDATE users SET email=?,verified=? WHERE name=? AND email IS NULL",
                        (email, self.mode == "smtp", name),
                    )
                except sqlite3.IntegrityError as exc:
                    raise ValueError("该邮箱不可用。") from exc
                if not change.rowcount:
                    raise ValueError("此账号已绑定邮箱。")
            elif action == "logout":
                db.execute("DELETE FROM sessions WHERE token=?", (token_hash(token, self.public),))
                name, cookie = "", ""
            elif action == "mark":
                if not name or name != body.get("name"):
                    raise ValueError("请刷新页面后重新登录。")
                key = body["key"]
                if key not in cards:
                    raise ValueError
                flags = valid_marks({key: body["flags"]}, cards).get(key)
                if flags:
                    db.execute(
                        "INSERT OR REPLACE INTO marks(name,work,flags,updated) VALUES(?,?,?,?)",
                        (name, key, json.dumps(flags), now),
                    )
                else:
                    db.execute("DELETE FROM marks WHERE name=? AND work=?", (name, key))
            elif action in community.ACTIONS:
                if action == "comment" and name:
                    throttle(db, "post:" + name, now, 60, 12)
                result = community.handle(db, action, body, name, cards, now)
                if result is not None:
                    return result, None
            return self._state(db, name, cards), cookie

    def set_admin(self, name, enable):
        """Local CLI only. Changing a role also revokes previously issued sessions."""
        with closing(self.connect()) as db, db:
            if not db.execute("UPDATE users SET admin=? WHERE name=?", (enable, name)).rowcount:
                raise ValueError("账号不存在。")
            db.execute("DELETE FROM sessions WHERE name=?", (name,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["promote", "demote"])
    parser.add_argument("name")
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(
            os.getenv("ATLAS_DATABASE")
            or Path(__file__).resolve().parent / "local/accounts.sqlite3"
        ),
    )
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("找不到账号数据库。")
    try:
        Accounts(args.database).set_admin(args.name, args.action == "promote")
    except ValueError as exc:
        parser.error(str(exc))
    print("Role updated. Existing sessions revoked.")
