"""Private profile and list operations, public reviews and moderator actions."""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS lists(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL REFERENCES users(name),
    title TEXT NOT NULL, description TEXT NOT NULL, UNIQUE(name,title)
);
CREATE TABLE IF NOT EXISTS list_items(
    list_id INTEGER REFERENCES lists(id) ON DELETE CASCADE, work TEXT NOT NULL, added INTEGER NOT NULL,
    PRIMARY KEY(list_id, work)
);
CREATE TABLE IF NOT EXISTS views(
    name TEXT REFERENCES users(name), work TEXT, updated INTEGER NOT NULL, visits INTEGER NOT NULL,
    PRIMARY KEY(name,work)
);
CREATE TABLE IF NOT EXISTS comments(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL REFERENCES users(name),
    work TEXT NOT NULL, text TEXT NOT NULL, rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
    created INTEGER NOT NULL, hidden INTEGER NOT NULL DEFAULT 0 CHECK(hidden IN (0,1)), UNIQUE(name,work)
);
CREATE INDEX IF NOT EXISTS comments_work ON comments(work,hidden,created DESC);
CREATE INDEX IF NOT EXISTS comments_recent ON comments(created DESC);
CREATE INDEX IF NOT EXISTS views_recent ON views(updated);
"""

ACTIONS = frozenset(
    {
        "profile",
        "list_create",
        "list_item",
        "list_edit",
        "list_delete",
        "view",
        "comments",
        "comment",
        "comment_delete",
        "admin",
        "moderate",
    }
)


def text(value, size, required=False):
    if not isinstance(value, str):
        raise ValueError("请填写文本。")
    value = value.strip()
    if (
        len(value) > size
        or (required and not value)
        or any(ord(c) < 32 and c not in "\n\r\t" for c in value)
    ):
        raise ValueError(f"请填写不超过 {size} 个字符的内容。")
    return value


def flag(value):
    if type(value) is not bool:
        raise ValueError
    return value


def number(value, minimum=1, maximum=2**63 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError
    return value


def logged_in(name):
    if not name:
        raise ValueError("请先登录。")


def profile(db, name):
    if not name:
        return dict(nickname="", bio="", avatar="", consent=False, email=""), False
    row = db.execute(
        "SELECT nickname,bio,avatar,consent,email,admin FROM users WHERE name=?", (name,)
    ).fetchone()
    nickname, bio, avatar, consent, email, admin = row
    return dict(
        nickname=nickname or name, bio=bio, avatar=avatar, consent=bool(consent), email=email or ""
    ), bool(admin)


def lists(db, name, cards):
    if not name:
        return []
    result = {}
    for i, title, description, work in db.execute(
        """
        SELECT l.id,l.title,l.description,i.work FROM lists l
        LEFT JOIN list_items i ON i.list_id=l.id WHERE l.name=?
        ORDER BY l.id DESC,i.added DESC,i.rowid DESC""",
        (name,),
    ):
        item = result.setdefault(i, dict(id=i, title=title, description=description, items=[]))
        if work in cards:
            item["items"].append(work)
    return list(result.values())


def change_list(db, name, action, body, cards, now):
    if action != "list_create":
        i = number(body["id"])
        if not db.execute("SELECT 1 FROM lists WHERE name=? AND id=?", (name, i)).fetchone():
            raise ValueError("没有找到这份片单。")
    if action == "list_delete":
        db.execute("DELETE FROM lists WHERE id=?", (i,))
    elif action == "list_item":
        key = body["key"]
        if key not in cards:
            raise ValueError("作品不存在。")
        if flag(body["add"]):
            if (
                db.execute("SELECT COUNT(*) FROM list_items WHERE list_id=?", (i,)).fetchone()[0]
                >= 200
            ):
                raise ValueError("单份片单最多可收藏 200 部作品。")
            db.execute("INSERT OR IGNORE INTO list_items VALUES(?,?,?)", (i, key, now))
        else:
            db.execute("DELETE FROM list_items WHERE list_id=? AND work=?", (i, key))
    else:
        title = text(body["title"], 50, True)
        description = text(body.get("description", ""), 240)
        try:
            if action == "list_create":
                if (
                    db.execute("SELECT COUNT(*) FROM lists WHERE name=?", (name,)).fetchone()[0]
                    >= 50
                ):
                    raise ValueError("每个账号最多可创建 50 份片单。")
                db.execute(
                    "INSERT INTO lists(name,title,description) VALUES(?,?,?)",
                    (name, title, description),
                )
            elif "description" in body:
                db.execute(
                    "UPDATE lists SET title=?,description=? WHERE id=?", (title, description, i)
                )
            else:
                db.execute("UPDATE lists SET title=? WHERE id=?", (title, i))
        except sqlite3.IntegrityError as exc:
            raise ValueError("已有同名片单。") from exc


REVIEW_SQL = """
    SELECT c.id,c.work,u.nickname,u.avatar,c.text,c.rating,c.created,c.name,c.hidden
    FROM comments c JOIN users u ON u.name=c.name
"""


def review(row, name):
    i, work, nickname, avatar, body, rating, created, author, hidden = row
    return dict(
        id=i,
        key=work,
        nickname=nickname or author,
        avatar=avatar,
        text=body,
        rating=rating,
        created=created,
        mine=author == name,
        hidden=bool(hidden),
    )


def comments(db, name, key, offset=0):
    count, average = db.execute(
        "SELECT COUNT(*),ROUND(AVG(rating),2) FROM comments WHERE work=? AND hidden=0", (key,)
    ).fetchone()
    mine = (
        db.execute(REVIEW_SQL + " WHERE c.work=? AND c.name=?", (key, name)).fetchone()
        if name
        else None
    )
    visible = db.execute(
        REVIEW_SQL
        + """
        WHERE c.work=? AND c.hidden=0 ORDER BY c.created DESC,c.id DESC LIMIT 30 OFFSET ?
    """,
        (key, offset),
    )
    return dict(
        comments=[review(r, name) for r in visible],
        average=average,
        count=count,
        mine=review(mine, name) if mine else None,
    )


def moderate(db, name, action, body):
    if not profile(db, name)[1]:
        raise ValueError("仅管理员可访问。")
    if action == "moderate":
        update = db.execute(
            "UPDATE comments SET hidden=? WHERE id=?", (flag(body["hidden"]), number(body["id"]))
        )
        if not update.rowcount:
            raise ValueError("评论已不存在。")
    total, hidden = db.execute("SELECT COUNT(*),COALESCE(SUM(hidden),0) FROM comments").fetchone()
    users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    cursor = db.execute(
        REVIEW_SQL + " ORDER BY c.created DESC,c.id DESC LIMIT 50 OFFSET ?",
        (number(body.get("offset", 0), 0),),
    )
    return dict(users=users, total=total, hidden=hidden, comments=[review(r, name) for r in cursor])


def handle(db, action, body, name, cards, now):
    if action != "comments":
        logged_in(name)
    if action == "profile":
        old, _ = profile(db, name)
        nickname = text(body.get("nickname", old["nickname"]), 24)
        bio = text(body.get("bio", old["bio"]), 200)
        avatar = text(body.get("avatar", old["avatar"]), 8)
        consent = flag(body.get("consent", old["consent"]))
        db.execute(
            "UPDATE users SET nickname=?,bio=?,avatar=?,consent=? WHERE name=?",
            (nickname, bio, avatar, consent, name),
        )
        if not consent:
            db.execute("DELETE FROM views WHERE name=?", (name,))
        return None
    if action.startswith("list_"):
        change_list(db, name, action, body, cards, now)
        return None
    if action in ("admin", "moderate"):
        return moderate(db, name, action, body)
    key = body["key"]
    if key not in cards:
        raise ValueError("作品不存在。")
    if action == "view":
        if profile(db, name)[0]["consent"]:
            # A refresh or double tap cannot add another vote in the same half hour.
            db.execute(
                """
                INSERT INTO views(name,work,updated,visits) VALUES(?,?,?,1)
                ON CONFLICT(name,work) DO UPDATE SET updated=excluded.updated,visits=visits+1
                WHERE excluded.updated>=updated+1800""",
                (name, key, now),
            )
        return {"ok": True}
    if action == "comment":
        body_text = text(body["text"], 1000, True)
        rating = number(body["rating"], 1, 5)
        db.execute(
            """
            INSERT INTO comments(name,work,text,rating,created) VALUES(?,?,?,?,?)
            ON CONFLICT(name,work) DO UPDATE
            SET text=excluded.text,rating=excluded.rating,created=excluded.created
            """,
            (name, key, body_text, rating, now),
        )
    elif action == "comment_delete":
        cursor = db.execute(
            "DELETE FROM comments WHERE name=? AND work=? AND id=?", (name, key, number(body["id"]))
        )
        if not cursor.rowcount:
            raise ValueError("不能删除这条评论。")
    elif action != "comments":
        raise ValueError
    return comments(db, name, key, number(body.get("offset", 0), 0))
