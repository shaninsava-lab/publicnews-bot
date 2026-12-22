"""Notify IndexNow about pages changed by the website deployment."""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree


BASE = "https://shaninsava-lab.github.io/publicnews-bot/"
HOST = "shaninsava-lab.github.io"
SITE = Path(__file__).resolve().parents[1] / "site"
CHANGED = Path(os.environ.get("INDEXNOW_CHANGED_FILE", "indexnow_changed.json"))
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}loc"


def sitemap_urls():
    root = ElementTree.parse(SITE / "sitemap.xml").getroot()
    urls = [node.text for node in root.iter(NS)]
    if not urls or any(not url or not url.startswith(BASE) for url in urls):
        raise ValueError("Sitemap contains an unexpected URL")
    return urls


def key_and_location():
    keys = [path for path in SITE.glob("*.txt") if len(path.stem) == 32 and all(c in "0123456789abcdef" for c in path.stem)]
    if len(keys) != 1:
        raise ValueError("Expected one IndexNow verification file")
    key = keys[0].stem
    if keys[0].read_text(encoding="utf-8") != key:
        raise ValueError("IndexNow verification file content does not match its name")
    return key, BASE + keys[0].name


def prepare():
    urls = sitemap_urls()
    new_articles = set(json.loads((SITE / "new_articles.json").read_text(encoding="utf-8")))
    if any(url not in urls or not url.startswith(BASE + "articles/") for url in new_articles):
        raise ValueError("New article list contains an unexpected URL")
    for url in urls:
        relative = url[len(BASE):]
        if not (SITE / (relative or "index.html")).is_file():
            raise FileNotFoundError(relative)

    def differs(url):
        relative = url[len(BASE):]
        local = SITE / (relative or "index.html")
        try:
            with urlopen(Request(url, headers={"User-Agent": "WORLD NEWS IndexNow/1.0"}), timeout=6) as response:
                previous = response.read()
        except (HTTPError, URLError, TimeoutError):
            previous = None
        return url if previous != local.read_bytes() else None

    with ThreadPoolExecutor(max_workers=16) as pool:
        changed = [url for url in pool.map(differs, (url for url in urls if "/articles/" not in url)) if url]
    changed.extend(url for url in urls if url in new_articles)
    CHANGED.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
    print(f"IndexNow: {len(changed)} changed page(s)")


def submit():
    urls = json.loads(CHANGED.read_text(encoding="utf-8"))
    if not urls:
        print("IndexNow: no changed pages")
        return
    if any(not isinstance(url, str) or not url.startswith(BASE) for url in urls):
        raise ValueError("Unexpected URL in IndexNow submission")
    key, location = key_and_location()
    payload = {"host": HOST, "key": key, "keyLocation": location, "urlList": urls}
    request = Request(
        "https://api.indexnow.org/indexnow",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "WORLD NEWS IndexNow/1.0"},
        method="POST",
    )
    with urlopen(request, timeout=20) as response:
        status = response.status
    if status not in (200, 202):
        raise RuntimeError(f"IndexNow returned HTTP {status}")
    print(f"IndexNow: HTTP {status} for {len(urls)} page(s)")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("prepare", "submit"):
        raise SystemExit("Usage: indexnow.py prepare|submit")
    {"prepare": prepare, "submit": submit}[sys.argv[1]]()
