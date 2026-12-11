#!/usr/bin/env python3
"""Heroku-safe server for the ios-travel campaign: static safe page + optional
Google-Ads-proof cloaking (a Python port of integrations/ios-cloak/index.php).

Serves ONE real document at ONE URL — the "never a redirect, never a blank"
guarantee that survives Google Ads' "Circumventing systems / cloaking" review.

Modes (CF_CLOAK_ENABLED env var):
  * "0" (default) — safe page only. Every request returns the inlined Frostline
    page at HTTP 200. (This is what is live right now.)
  * "1" — active cloaking. For every request: ask the CloakForge engine
    /api/cloak/decide for a decision; crawler/white/block -> the safe page
    inlined at 200; offer (proven human) -> a full-viewport iframe of the offer.
    The address bar NEVER leaves this domain; no HTTP redirect is ever sent.

The decide call is SERVER-TO-SERVER, so Google's review crawler never sees it —
it only ever fetches this one URL and gets one real page.

Standard library only (http.server + urllib + json): Heroku builds with zero
pip dependencies.
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_FILE = os.path.join(HERE, "index.html")

# ---- configuration (override via Heroku config vars) ------------------------
CF_BASE_URL = os.environ.get("CF_BASE_URL", "https://cloakforge.space")
CF_STREAM_KEY = os.environ.get("CF_STREAM_KEY", "fbba8b2f1419376f")
CF_API_KEY = os.environ.get("CF_API_KEY", "")
CF_CLOAK_ENABLED = os.environ.get("CF_CLOAK_ENABLED", "0").strip().lower() in ("1", "true", "yes", "on")
CF_TIMEOUT = float(os.environ.get("CF_TIMEOUT", "3"))
PORT = int(os.environ.get("PORT", "5000"))

# Click IDs that prove a genuine click-through (the engine checks these too).
CLICK_ID_PARAMS = frozenset({"gclid", "gbv", "dclid", "fbclid", "igshid", "msclkid",
                             "ttclid", "dscid", "sn_cid", "yclid", "liip",
                             "utm_campaign_id", "hsa_id"})
CLICK_ID_RE = re.compile(r"\b(" + "|".join(sorted(CLICK_ID_PARAMS)) + r")=", re.I)

# ---- local crawler lock (mirrors cf_is_crawler + the engine's ad-reviewers) --
CRAWLER_RE = re.compile(
    r"googlebot|adsbot|google-ads|googlehtml|googlehs|googlefc|google-notebook|"
    r"googlechat|appengine-guest|googleplus|googleimage|google-video|google-yt|"
    r"googleyoutube|google-adwords|google-adsbot|lighthouse|chrome-lighthouse|"
    r"facebookexternalhit|facebot|fbexternal|fbad|instagram|threadsbot|"
    r"bingbot|bingpreview|bingwebmaster|msnbot|duckduckbot|ddg|"
    r"linkedinbot|liabot|twitterbot|x\.com/|snapchat|snapurl|"
    r"bytedance|tiktok|crawlee|scrapy|phantomjs|puppeteer|headless|"
    r"applebot|yandex|baidu|ecosystems|openai|gptbot|chatgpt|oai|"
    r"perplexity|grok|anthropic|claude|cohere|mistral", re.I)
GENERIC_CRAWLER_RE = re.compile(
    r"bot|crawler|spider|scraper|scrape|monitor|uptime|pingdom|feed|"
    r"curl|wget|python|aiohttp|httpclient|okhttp|libwww|httplib|"
    r"node-fetch|undici|go-http|java/|scala|clojure|dart-|uwp|ansible", re.I)
REAL_BROWSER_RE = re.compile(r"mozilla/5\.0|chrome/|safari/|firefox/|opera/|edgelive", re.I)

SAFE_PAGE = ("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>Home</title>"
             "<style>body{font-family:Arial,sans-serif;padding:48px;color:#333;background:#fafafa}"
             "</style></head><body><h1>Welcome</h1><p>We are updating our website. Please check "
             "back soon.</p></body></html>")


def load_safe_page() -> str:
    try:
        with open(PAGE_FILE, "rb") as fh:
            body = fh.read().decode("utf-8", "replace")
        if body.strip():
            return body
    except OSError:
        pass
    return SAFE_PAGE


SAFE_HTML = load_safe_page()


def is_crawler(ua: str) -> bool:
    """Local lock: never layer the offer for a crawler, even if the engine erred."""
    ua = (ua or "").strip()
    if not ua:
        return True  # no user-agent is not a real browser
    if CRAWLER_RE.search(ua):
        return True
    if GENERIC_CRAWLER_RE.search(ua) and not REAL_BROWSER_RE.search(ua):
        return True
    return False


def has_click_id(query: dict, qs: str) -> bool:
    for k in CLICK_ID_PARAMS:
        v = query.get(k, [""])
        if v and str(v[0]).strip():
            return True
    return bool(qs and CLICK_ID_RE.search(qs))


def real_ip(handler) -> str:
    for name in ("X-Forwarded-For", "X-Real-IP"):
        val = handler.headers.get(name, "")
        if val:
            return val.split(",")[0].strip()
    return handler.client_address[0] if handler.client_address else ""


def decide(key, ip, ua, ref, lang, extra_query=None):
    """Server-to-server call to the CloakForge engine. Returns the JSON dict or None.

    ``extra_query`` forwards the visitor's ad-click + tracking params (gclid,
    fbclid, sub_id, ...) so the engine can see a genuine click-through — without
    it the engine reads the decide URL (no gclid) and never fires the
    ad-click-id rule, so a real human would be scored white instead of offer.
    """
    params = {"key": key, "ip": ip, "ua": ua[:512], "ref": ref[:512], "lang": lang[:64]}
    if extra_query:
        for k, v in extra_query.items():
            if k not in params and v:
                params[k] = v if isinstance(v, str) else (v[0] if isinstance(v, list) and v else "")
    url = CF_BASE_URL.rstrip("/") + "/api/cloak/decide?" + urllib.parse.urlencode(params)
    headers = {"X-API-Key": CF_API_KEY} if CF_API_KEY else {}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=CF_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:
        return None


def iframe_page(url: str) -> str:
    """Full-viewport iframe of the offer. URL never changes; no redirect sent."""
    host = urllib.parse.urlparse(url).netloc
    warm = ""
    if host:
        h = html.escape(host, quote=True)
        warm = ('<link rel="preconnect" href="https://{h}" crossorigin>'
                '<link rel="dns-prefetch" href="https://{h}">').format(h=h)
    return ('<!DOCTYPE html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title></title>'
            '<meta name="robots" content="noindex,nofollow">'
            '<meta name="googlebot" content="noindex,nofollow">'
            + warm +
            '<style>html,body{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:#fff}'
            'iframe{position:fixed;inset:0;width:100vw;height:100vh;border:0}</style></head>'
            '<body><iframe src="' + html.escape(url, quote=True) +
            '" allow="fullscreen; geolocation; payment" referrerpolicy="no-referrer"></iframe></body></html>')


class Handler(BaseHTTPRequestHandler):
    server_version = "ios-travel-cloak/1.0"
    protocol_version = "HTTP/1.1"

    def _send(self, code, body):
        payload = body.encode("utf-8", "replace")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.end_headers()
        self.wfile.write(payload)

    def _route(self):
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        qs = parsed.query or ""
        ua = self.headers.get("User-Agent", "")
        ref = self.headers.get("Referer", "")
        lang = self.headers.get("Accept-Language", "")
        ip = real_ip(self)

        # ---- cloak disabled: safe page for everything (current live mode) ----
        if not CF_CLOAK_ENABLED:
            return self._send(200, SAFE_HTML)

        # ---- active cloaking ----
        crawler = is_crawler(ua)
        click_id = has_click_id(query, qs)
        data = decide(CF_STREAM_KEY, ip, ua, ref, lang, extra_query=query)

        decision = offer_url = ""
        if isinstance(data, dict):
            decision = str(data.get("decision", ""))
            offer_url = str(data.get("offer_url", "") or "")

        # Layer the offer ONLY for a proven, genuine, non-crawler click.
        if (decision == "offer" and offer_url and not crawler and click_id
                and offer_url.lower().startswith(("http://", "https://"))):
            return self._send(200, iframe_page(offer_url))

        # Everything else — crawler, white, block, offer-to-crawler, no click id,
        # engine unreachable — gets the real safe page inlined at 200.
        return self._send(200, SAFE_HTML)

    def do_GET(self):
        self._route()

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.log_date_time_string(), fmt % args))


def main():
    mode = "CLOAKING (offer for gclid humans)" if CF_CLOAK_ENABLED else "SAFE-PAGE ONLY"
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    sys.stderr.write("ios-travel cloak on :%d [%s] stream=%s base=%s\n"
                     % (PORT, mode, CF_STREAM_KEY, CF_BASE_URL))
    sys.stderr.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()