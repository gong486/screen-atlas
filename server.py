"""Shared WSGI app for local previews and a single persistent production instance."""

import argparse
import json
import logging
import os
import re
import threading
import time
import webbrowser
from collections import Counter
from contextlib import closing
from html import escape
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qsl
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from accounts import ACTIONS, TTL, Accounts, valid_marks
from discovery import daily, related
from engine import ROOT, Catalog
from features import GENRES
from library import FORMATS, browse
from metadata import Details
from signals import Maintenance, personal, profile
from themes import EN_MOTIFS

LIMIT = 1500000
DATABASE = ROOT / "local/accounts.sqlite3"
CSP = "default-src 'self'; img-src 'self' https://image.tmdb.org https://images.metahub.space https://live.metahub.space https://*.doubanio.com https://static.tvmaze.com; style-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
STATIC = {
    "/app.js": "text/javascript",
    "/social.js": "text/javascript",
    "/style.css": "text/css",
    "/social.css": "text/css",
}


def reply(body, code=200, mime="application/json", cookie=None):
    if mime == "application/json":
        body = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if isinstance(body, str):
        body = body.encode()
    return code, mime, body, cookie


class Application:
    def __init__(self, database=DATABASE, media=None, origin="", catalog=None):
        if origin and not re.fullmatch(r"https://[a-z0-9.-]+(?::\d{1,5})?", origin):
            raise RuntimeError(
                "Set ATLAS_ORIGIN to the public HTTPS origin without a trailing path."
            )
        self.origin = origin
        self.accounts = Accounts(database, public=bool(origin))
        self.catalog = catalog or Catalog(media=media)
        self.details = Details()
        self.jobs = Maintenance(self.accounts)
        self.meta = dict(
            count=len(self.catalog.cards),
            genres=GENRES,
            formats=FORMATS,
            counts=Counter(w["category"] for w in self.catalog.cards.values()),
            themes=EN_MOTIFS,
        )
        self.report = {
            "study": json.loads((ROOT / "data/study.json").read_bytes()),
            "benchmark": json.loads((ROOT / "data/benchmark.json").read_bytes())["rows"],
        }

    def __call__(self, env, start_response):
        try:
            code, mime, body, cookie = self.route(env)
        except (
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
            OverflowError,
            CookieError,
            RecursionError,
        ) as exc:
            msg = (
                str(exc)
                if isinstance(exc, ValueError) and str(exc).endswith("。")
                else "请求参数有误。"
            )
            code, mime, body, cookie = reply({"error": msg}, 400)
        except Exception:
            logging.exception("Request failed")
            code, mime, body, cookie = reply({"error": "服务暂时不可用，请稍后重试。"}, 500)
        headers = [
            ("Content-Type", mime + ("" if mime == "image/jpeg" else "; charset=utf-8")),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "public, max-age=86400" if mime == "image/jpeg" else "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", CSP),
        ]
        if cookie is not None:
            secure = "; Secure" if self.origin else ""
            headers.append(
                (
                    "Set-Cookie",
                    f"atlas={cookie}; Max-Age={TTL if cookie else 0}; HttpOnly; SameSite=Lax; Path=/api/{secure}",
                )
            )
        start_response(f"{code} {HTTPStatus(code).phrase}", headers)
        return [b"" if env["REQUEST_METHOD"] == "HEAD" else body]

    def route(self, env):
        path = env["PATH_INFO"]
        method = env["REQUEST_METHOD"]
        if path == "/healthz":
            return reply({"ready": True, "count": self.meta["count"]})
        host = env.get("HTTP_HOST", "")
        port = env["SERVER_PORT"]
        expected = self.origin or "http://" + host
        if (self.origin and "https://" + host != self.origin) or (
            not self.origin and host not in {f"127.0.0.1:{port}", f"localhost:{port}"}
        ):
            return reply({"error": "Invalid host"}, 403)
        if method in ("GET", "HEAD"):
            return self.read(
                path, dict(parse_qsl(env.get("QUERY_STRING", ""), max_num_fields=16)), expected
            )
        if method != "POST" or not path.startswith("/api/"):
            return reply({"error": "Method not allowed"}, 405)
        if (
            env.get("HTTP_ORIGIN", "" if self.origin else expected) != expected
            or env.get("CONTENT_TYPE", "").split(";")[0] != "application/json"
        ):
            return reply({"error": "Invalid origin"}, 403)
        length = int(env.get("CONTENT_LENGTH") or "0")
        if not 0 < length <= LIMIT:
            raise ValueError
        body = json.loads(env["wsgi.input"].read(length))
        if not isinstance(body, dict):
            raise ValueError
        jar = SimpleCookie(env.get("HTTP_COOKIE", ""))
        token = jar["atlas"].value if "atlas" in jar else ""
        return self.post(path[5:], body, token, env["REMOTE_ADDR"])

    def post(self, action, body, token, client):
        c = self.catalog
        if action == "detail":
            card = c.cards[body["id"]]
            return reply(
                dict(
                    work=dict(card, size=len(c.series.get(card["series"], []))),
                    **self.details.get(card),
                )
            )
        if action in ("home", "related", "browse"):
            marks = valid_marks(body.get("marks", {}), c.cards)
            extra = {}
            if token:
                with closing(self.accounts.connect()) as db:
                    name = self.accounts._identity(db, token, int(time.time()))
                    if name:
                        extra = personal(db, name)
                        marks = {
                            k: json.loads(f)
                            for k, f in db.execute(
                                "SELECT work,flags FROM marks WHERE name=?", (name,)
                            )
                            if k in c.cards
                        }
            if action == "browse":
                return reply(browse(c, body, marks))
            vector, scores = profile(c.cards, marks, extra)
            if action == "home":
                return reply(daily(c, body, marks, vector, scores, self.jobs.snapshot))
            return reply(related(c, body, marks, vector, self.jobs.snapshot))
        if action not in ACTIONS:
            return reply({"error": "Not found"}, 404)
        result, cookie = self.accounts.handle(action, body, token, c.cards, client=client)
        if action in (
            "comment",
            "comment_delete",
            "moderate",
            "profile",
            "mark",
            "list_item",
            "list_delete",
        ):
            self.jobs.wake.set()
        if action in ("admin", "moderate"):
            result.update(
                self.report,
                maintenance={"updated": self.jobs.snapshot["updated"], "failed": self.jobs.failed},
            )
            for review in result["comments"]:
                card = c.cards.get(review["key"], {})
                review["title"] = card.get("zh") or card.get("title", "")
                review["title_en"] = card.get("title", "")
        return reply(result, cookie=cookie)

    def read(self, path, q, origin):
        c = self.catalog
        if path == "/api/info":
            return reply(self.meta)
        if path == "/api/search":
            return reply(
                c.search(
                    q.get("q", "").strip(),
                    q.get("category", ""),
                    max(0, int(q.get("offset", 0))),
                    min(40, max(1, int(q.get("limit", 20)))),
                )
            )
        if path == "/api/works":
            return reply([c.cards[k] for k in q.get("ids", "").split(",")[:200] if k in c.cards])
        if path == "/api/recommend":
            seed, second = q.get("id"), q.get("second", "")
            if seed not in c.cards or (second and second not in c.cards):
                return reply({"error": "Unknown work"}, 404)
            lanes = c.rank(
                seed,
                second,
                q.get("mode", "discovery"),
                float(q.get("x", ".5")),
                int(q.get("k", 5)),
                float(q.get("min", 0)),
                q.get("avoid") == "1",
                q.get("exclude", "").split(","),
            )
            return reply({"seeds": [c.cards[k] for k in (seed, second) if k], "lanes": lanes})
        if path.startswith("/poster/"):
            k = path[8:]
            if k in c.cards and k in c.posters:
                return reply(c.posters[k].read_bytes(), mime="image/jpeg")
        if path in STATIC:
            return reply((ROOT / "web" / path[1:]).read_bytes(), mime=STATIC[path])
        if path == "/robots.txt":
            rules = (
                "Disallow: /api/\nSitemap: " + origin + "/sitemap.xml"
                if self.origin
                else "Disallow: /"
            )
            return reply("User-agent: *\n" + rules + "\n", mime="text/plain")
        if path == "/sitemap.xml":
            urls = ["/"] + ["/title/" + k for k in c.cards]
            return reply(
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + "".join(f"<url><loc>{origin}{url}</loc></url>" for url in urls)
                + "</urlset>",
                mime="application/xml",
            )
        item = c.cards.get(path[7:]) if path.startswith("/title/") else None
        if path in ("/", "/index.html") or item:
            html = (ROOT / "web/index.html").read_text("utf8")
            text = "探索电影与剧集。创建片单，按故事主题发现下一部作品。"
            canonical = origin + "/"
            if item:
                canonical = origin + path
                title = escape(f"{item['zh']} ({item['year']}) · Screen Atlas")
                text = item["description_zh"] or item["description"]
                html = re.sub("<title>.*?</title>", lambda m: "<title>" + title + "</title>", html)
                html = html.replace(
                    "</body>", f"<noscript><h1>{title}</h1><p>{escape(text)}</p></noscript></body>"
                )
            return reply(
                html.replace(
                    "</head>",
                    f'<link rel="canonical" href="{canonical}"><meta name="description" content="{escape(text[:160])}"></head>',
                ),
                mime="text/html",
            )
        return reply({"error": "Not found"}, 404)


class Local(ThreadingMixIn, WSGIServer):
    # Windows SO_REUSEADDR can hand the same preview port to two live versions.
    allow_reuse_address = os.name != 'nt'
    daemon_threads = True
    request_queue_size = 48

    def server_close(self):
        if getattr(self, "application", None):
            self.get_app().jobs.close()
        super().server_close()


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def create(port=8766, media=None, database=DATABASE):
    http = make_server("127.0.0.1", port, None, server_class=Local, handler_class=Quiet)
    http.set_app(Application(database, media))
    return http


def production():
    from waitress import serve

    origin = os.getenv("ATLAS_ORIGIN", "").rstrip("/")
    if not origin and os.getenv("RENDER_EXTERNAL_HOSTNAME"):
        origin = "https://" + os.environ["RENDER_EXTERNAL_HOSTNAME"]
    if not origin:
        raise RuntimeError("Public origin required")
    app = Application(Path(os.getenv("ATLAS_DATABASE", str(DATABASE))), origin=origin)
    try:
        serve(
            app,
            host="0.0.0.0",
            port=int(os.getenv("PORT", "10000")),
            threads=6,
            max_request_body_size=LIMIT,
            max_request_header_size=32768,
            channel_timeout=30,
            ident="Screen Atlas",
            trusted_proxy=os.getenv("ATLAS_PROXY") or None,
            trusted_proxy_headers={"x-forwarded-for"} if os.getenv("ATLAS_PROXY") else set(),
        )
    finally:
        app.jobs.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--media", type=Path)
    cli.add_argument("--port", type=int, default=8766)
    cli.add_argument("--no-browser", action="store_true")
    cli.add_argument("--public", action="store_true")
    args = cli.parse_args()
    if args.public:
        production()
    else:
        try:
            http = create(args.port, args.media)
        except OSError:
            if args.port != 8766:
                raise
            try:
                http = create(18766, args.media)
            except OSError:
                http = create(0, args.media)
        url = f"http://127.0.0.1:{http.server_port}/"
        print("Screen Atlas ·", url, flush=True)
        if not args.no_browser:
            threading.Timer(0.5, webbrowser.open, args=(url,)).start()
        with http:
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass
