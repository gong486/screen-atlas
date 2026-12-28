"""Local-only Screen Atlas web app. All recommendations are computed at request time."""

import argparse
import json
import mimetypes
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from engine import ROOT, Catalog
from features import GENRES
from themes import EN_MOTIFS


def create(port=8766, media=None):
    catalog = Catalog(media=media)
    meta = {
        "count": len(catalog.cards),
        "genres": GENRES,
        "themes": EN_MOTIFS,
        "study": json.loads((ROOT / "data/study.json").read_text("utf8")),
        "benchmark": json.loads((ROOT / "data/benchmark.json").read_text("utf8"))["rows"],
    }

    class Handler(BaseHTTPRequestHandler):
        def send(self, body, mime="application/json; charset=utf-8", code=200):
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
                "default-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
            )
            self.end_headers()
            try:
                self.wfile.write(body)
            except (ConnectionResetError, BrokenPipeError):
                pass

        def log_message(self, *args):
            pass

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
                if path.startswith("/poster/") and media:
                    key = path.removeprefix("/poster/")
                    if key in catalog.cards and catalog.cards[key].get("poster"):
                        return self.send(
                            (media / "web/posters" / f"{key}.jpg").read_bytes(), "image/jpeg"
                        )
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
    cli.add_argument(
        "--media", type=Path, help="Optional local catalog with descriptions and posters"
    )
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
