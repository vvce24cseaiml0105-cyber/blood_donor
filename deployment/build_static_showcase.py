"""Build a static showcase of the public pages for free Firebase Hosting (Spark plan).

The real app (logins, registration, owner/admin data log, live updates) needs the Flask
server + MySQL, so it runs locally. This script snapshots the public pages from a running
local server into firebase-static/, which `firebase deploy --config firebase.static.json`
publishes.

    python -m flask --app app run --port 5000      # in one terminal
    python deployment/build_static_showcase.py     # in another
    firebase deploy --only hosting --config firebase.static.json
"""
import os
import re
import shutil
import sys
import urllib.request

BASE = os.environ.get("SHOWCASE_SOURCE", "http://127.0.0.1:5000")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "firebase-static")
# Public URL of the full app (e.g. a Cloudflare tunnel to the laptop). When set, Login,
# Register, Owner, search and every other server feature open the live app there.
FULL_APP_URL = os.environ.get("FULL_APP_URL", "").rstrip("/")

# local path -> file written (served with cleanUrls, so /availability serves availability.html)
PAGES = {
    "/": "index.html",
    "/availability": "availability.html",
    "/directory": "directory.html",
    "/mysuru": "mysuru.html",
    "/camps/": "camps.html",
    "/forecast/": "forecast.html",
    "/live": "live.html",
}
CLEAN = {p: "/" if f == "index.html" else "/" + f[:-5] for p, f in PAGES.items()}
CLEAN["/karnataka"] = "/mysuru"
CLEAN["/camps"] = "/camps"
CLEAN["/forecast"] = "/forecast"

BANNER_LIVE = """
<div class="showcase-strip" role="note">
  <strong>Online showcase.</strong> Login, registration, donor search, emergency requests and the
  owner data log open the <a href="{url}/login">full live app</a> (Flask + MySQL).
</div>
"""

BANNER = """
<div class="showcase-strip" role="note">
  <strong>Online showcase.</strong> These pages are a read-only snapshot of the project.
  Logins, donor registration, search, emergency requests and the owner data log run on the
  full Flask + MySQL app (<a href="/local-only">why?</a>).
</div>
"""

def fetch(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return r.read().decode("utf-8")


def rewrite_href(m):
    attr, url = m.group(1), m.group(2)
    if not url.startswith("/") or url.startswith("//") or url.startswith("/static/"):
        return m.group(0)
    path, frag = (url.split("#", 1) + [""])[:2]
    path = path.split("?", 1)[0]
    if path not in CLEAN and FULL_APP_URL:
        return f'{attr}="{FULL_APP_URL}{url}"'
    target = CLEAN.get(path, "/local-only")
    if frag and target != "/local-only":
        target += "#" + frag
    return f'{attr}="{target}"'


def transform(html):
    html = re.sub(r'(href)="([^"]*)"', rewrite_href, html)
    # forms need the server: send them to the live app, or to the explanation page
    if FULL_APP_URL:
        html = re.sub(r'<form([^>]*?)action="(/[^"]*)"', lambda m: f'<form{m.group(1)}action="{FULL_APP_URL}{m.group(2)}"', html)
    else:
        html = re.sub(r'<form([^>]*?)action="[^"]*"', r'<form\1action="/local-only"', html)
        html = re.sub(r'<form([^>]*?)method="post"', r'<form\1method="get"', html)
    html = re.sub(r'<input type="hidden" name="csrf_token"[^>]*>', "", html)
    html = re.sub(r'\sdata-results-url="[^"]*"', "", html)
    # live polling has no API to call on static hosting
    html = re.sub(r'<script src="/static/js/live\.js"[^>]*></script>', "", html)
    banner = BANNER_LIVE.format(url=FULL_APP_URL) if FULL_APP_URL else BANNER
    html = html.replace('<main id="main">', banner + '<main id="main">', 1)
    return html


def main():
    try:
        fetch("/")
    except OSError as e:
        sys.exit(f"Local server not reachable at {BASE} ({e}). Start it first.")
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "static"), os.path.join(OUT, "static"))

    for path, name in PAGES.items():
        html = transform(fetch(path))
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(html)
        print(f"  {path:<14} -> {name}")

    # explanation page, built from the home page's layout
    home = transform(fetch("/"))
    body = """
<section class="page-hero"><div class="container">
  <span class="eyebrow">Full app</span>
  <h1>This part runs on the full app</h1>
  <p>Logging in, registering as a donor or finder, searching donors, raising emergency requests,
  hospital stock updates and the owner/admin data log (with Excel export) all need the Flask
  server and its MySQL database. This free Firebase site is a read-only snapshot of the public
  pages; the complete system is demonstrated running on the project laptop.</p>
  <p><a class="btn btn-primary" href="/">Back to the showcase</a>""" + (f""" <a class="btn btn-ghost" href="{FULL_APP_URL}/login">Open the full app</a>""" if FULL_APP_URL else "") + """</p>
</div></section>
"""
    page = re.sub(r'<main id="main">.*?</main>', '<main id="main">' + body + "</main>", home, count=1, flags=re.S)
    page = re.sub(r"<title>.*?</title>", "<title>Runs on the full app · Blood Donor Finder</title>", page, count=1, flags=re.S)
    for name in ("local-only.html", "404.html"):
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(page)

    with open(os.path.join(OUT, "static", "css", "style.css"), "a", encoding="utf-8") as f:
        f.write("\n.showcase-strip { background: #1f2937; color: #fff; text-align: center; padding: 8px 16px; font-size: .88rem; }\n"
                ".showcase-strip a { color: #fecaca; text-decoration: underline; }\n")
    print(f"Static showcase written to {OUT}")


if __name__ == "__main__":
    main()
