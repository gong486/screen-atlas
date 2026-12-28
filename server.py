"""Local-only Screen Atlas web app. All recommendations are computed at request time."""

import argparse
import json
import mimetypes
import threading
import webbrowser
from collections import Counter
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from accounts import TTL, Accounts, valid_marks
from engine import ROOT, Catalog
from features import GENRES
from library import FORMATS, browse
from themes import EN_MOTIFS


def create(port=8766, media=None, database=ROOT / "local/accounts.sqlite3"):
    accounts = Accounts(database)
    catalog = Catalog(media=media)
    meta = {
        "count": len(catalog.cards),
        "genres": GENRES,
        "formats": FORMATS,
        "counts": Counter(w["category"] for w in catalog.cards.values()),
        "themes": EN_MOTIFS,
        "study": json.loads((ROOT / "data/study.json").read_text("utf8")),
        "benchmark": json.loads((ROOT / "data/benchmark.json").read_text("utf8"))["rows"],
    }

    class Handler(BaseHTTPRequestHandler):
        def send(self, body, mime="application/json; charset=utf-8", code=200, cookie=None):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header(
                "Cache-Control", "private, max-age=86400" if mime == "image/jpeg" else "no-cache"
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' https://image.tmdb.org https://images.metahub.space https://*.doubanio.com https://static.tvmaze.com; style-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
            )
            if cookie is not None:
                self.send_header(
                    "Set-Cookie",
                    f"atlas={cookie}; Max-Age={TTL if cookie else 0}; HttpOnly; SameSite=Strict; Path=/api/",
                )
            self.end_headers()
            try:
                self.wfile.write(body)
            except (ConnectionResetError, BrokenPipeError):
                pass

        def log_message(self, *args):
            pass

        def do_POST(self):
            host = self.headers.get("Host", "")
            if (
                host
                not in (
                    f"127.0.0.1:{self.server.server_port}",
                    f"localhost:{self.server.server_port}",
                )
                or self.headers.get("Origin", "http://" + host) != "http://" + host
                or self.headers.get_content_type() != "application/json"
            ):
                return self.send({"error": "Invalid origin"}, code=403)
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 1500000:
                    raise ValueError
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict):
                    raise ValueError
                if self.path == "/api/browse":
                    return self.send(
                        browse(catalog, body, valid_marks(body.get("marks", {}), catalog.cards))
                    )
                if self.path not in (
                    "/api/me",
                    "/api/mark",
                    "/api/login",
                    "/api/register",
                    "/api/logout",
                ):
                    return self.send({"error": "Not found"}, code=404)
                jar = SimpleCookie(self.headers.get("Cookie", ""))
                token = jar["atlas"].value if "atlas" in jar else ""
                result, cookie = accounts.handle(self.path[5:], body, token, catalog.cards)
                return self.send(result, cookie=cookie)
            except (
                KeyError,
                ValueError,
                TypeError,
                AttributeError,
                OverflowError,
                CookieError,
            ) as e:
                return self.send(
                    {
                        "error": str(e)
                        if isinstance(e, ValueError) and str(e).endswith("。")
                        else "Invalid request"
                    },
                    code=400,
                )

        def do_GET(self):
            try:
                url = urlsplit(self.path)
                path = url.path
                q = dict(parse_qsl(url.query, max_num_fields=16))
                if path == "/api/info":
                    return self.send(meta)
                if path == "/api/search":
                    return self.send(
                        catalog.search(
                            q.get("q", "").strip(),
                            q.get("category", ""),
                            max(0, int(q.get("offset", 0))),
                            min(40, max(1, int(q.get("limit", 20)))),
                        )
                    )
                if path == "/api/works":
                    return self.send(
                        [
                            catalog.cards[k]
                            for k in q.get("ids", "").split(",")[:200]
                            if k in catalog.cards
                        ]
                    )
                if path == "/api/recommend":
                    seed = q["id"]
                    second = q.get("second", "")
                    lanes = catalog.rank(
                        seed,
                        second,
                        q.get("mode", "discovery"),
                        float(q.get("x", ".5")),
                        int(q.get("k", 5)),
                        float(q.get("min", 0)),
                        q.get("avoid") == "1",
                        q.get("exclude", "").split(","),
                    )
                    return self.send(
                        {"seeds": [catalog.cards[t] for t in (seed, second) if t], "lanes": lanes}
                    )
                if path.startswith("/poster/"):
                    key = path.removeprefix("/poster/")
                    if key in catalog.cards and catalog.cards[key].get("poster"):
                        return self.send(catalog.posters[key].read_bytes(), "image/jpeg")
                if path in ("/", "/app.js", "/style.css", "/index.html"):
                    name = path[1:] or "index.html"
                    return self.send(
                        (ROOT / "web" / name).read_bytes(),
                        mimetypes.guess_type(name)[0] + "; charset=utf-8",
                    )
                self.send({"error": "Not found"}, code=404)
            except KeyError:
                self.send({"error": "Unknown work"}, code=404)
            except (ValueError, OverflowError):
                self.send({"error": "Invalid parameters"}, code=400)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--media", type=Path, help="Optional local poster archive")
    cli.add_argument("--port", type=int, default=8766)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    try:
        http = create(args.port, args.media)
    except OSError:
        if args.port != 8766:
            raise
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
