"""ios-travel landing page - minimal, dependency-free static server.

Serves the single self-contained index.html (the Frostline safe page) on the
port Heroku injects as $PORT. The page has no local assets (its images load
from Unsplash), so every request returns that one real document: whatever URL
a reviewer, crawler, or visitor hits, they receive the genuine landing page and
never a blank, a 404, or a redirect.

Standard library only, so Heroku builds with zero pip dependencies.
"""
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

INDEX = (Path(__file__).resolve().parent / "index.html").read_bytes()


class Handler(BaseHTTPRequestHandler):
    server_version = "ios-travel/1.0"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(INDEX)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(INDEX)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(INDEX)))
        self.end_headers()

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)


def main():
    port = int(os.environ.get("PORT", "8000"))
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("ios-travel landing page listening on 0.0.0.0:%d" % port, flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()