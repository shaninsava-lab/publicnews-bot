"""Use source photographs where available, with clearly labelled real-photo fallbacks."""

from io import BytesIO
import ipaddress
import re
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


BASE = "https://shaninsava-lab.github.io/publicnews-bot/"
IMAGES = Path(__file__).resolve().parents[1] / "site" / "images"
FALLBACKS = {
    "earth": ("earth.jpg", "NASA / Wikimedia Commons, общественное достояние", "https://commons.wikimedia.org/wiki/File:The_Blue_Marble,_AS17-148-22727.jpg"),
    "moscow": ("moscow.jpg", "Wikimedia Commons, CC0", "https://commons.wikimedia.org/wiki/File:Skyline_Moscow_May_2024.jpg"),
    "technology": ("technology.jpg", "Wikimedia Commons, CC0", "https://commons.wikimedia.org/wiki/File:Front_of_server_racks_at_NERSC.jpg"),
    "sport": ("sport.jpg", "Wikimedia Commons, CC0", "https://commons.wikimedia.org/wiki/File:Wembley_Association_Football_Stadium.jpg"),
}
TECH_CATEGORIES = {"ИИ", "Технологии", "Крипта", "Наука", "Игры", "🤖 ТЕХНОЛОГИИ БУДУЩЕГО"}


def fallback_key(category="", title=""):
    if category == "Спорт":
        return "sport"
    if "москв" in (category + " " + title).lower() or category == "Москва":
        return "moscow"
    if category in TECH_CATEGORIES:
        return "technology"
    return "earth"


def fallback(category="", title=""):
    name, credit, page = FALLBACKS[fallback_key(category, title)]
    return {
        "image": BASE + "images/" + name,
        "image_kind": "illustration",
        "image_credit": credit,
        "image_credit_url": page,
    }


def safe_photo_url(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.password:
        return ""
    host = (parsed.hostname or "").lower()
    if host == "localhost" or host.endswith((".local", ".internal")):
        return ""
    try:
        if not ipaddress.ip_address(host).is_global:
            return ""
    except ValueError:
        pass
    lower = (parsed.path + " " + parsed.query).lower()
    if any(word in lower for word in (".svg", ".gif", "logo", "avatar", "icon", "placeholder", "ai-image", "ai_image", "generated", "midjourney", "dall-e")):
        return ""
    return value


def rss_photo(entry):
    candidates = []
    for key in ("media_content", "media_thumbnail", "enclosures"):
        for media in entry.get(key, []) or []:
            if media.get("type", "").startswith("video/"):
                continue
            candidates.append(media.get("url") or media.get("href"))
    for key in ("summary", "description"):
        soup = BeautifulSoup(entry.get(key, "") or "", "html.parser")
        for img in soup.select("img[src]"):
            candidates.append(img.get("src"))
    for candidate in candidates:
        url = safe_photo_url(candidate)
        if url:
            return url
    return ""


def article_photo(entry, category, title, source, source_url):
    url = rss_photo(entry)
    details = BeautifulSoup((entry.get("summary", "") or "") + " " + (entry.get("description", "") or ""), "html.parser").get_text(" ", strip=True)
    if re.search(r"(?:источник\s+изображения|иллюстрац(?:ия|ии)|фото)\s*[:—-]\s*(?:ии|ai\b|gemini|нейросет|midjourney|dall[- ]?e)|изображени[ея]\s+сгенерирован", details, re.I):
        url = ""
    if source in {"iXBT", "Хабр", "3DNews", "ForkLog", "N+1"}:
        url = ""
    if url:
        return {
            "image": url,
            "image_kind": "source",
            "image_credit": "Фото из публикации «" + source + "»",
            "image_credit_url": source_url,
        }
    return fallback(category, title)


def telegram_photo(article):
    """Return a Telegram-safe JPEG and actual photo credit, falling back on a local real photo."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    primary = article.get("image", "")
    candidates = []
    if article.get("image_kind") == "source" and safe_photo_url(primary):
        candidates.append((primary, article.get("image_credit", "")))
    key = fallback_key(article.get("cat", ""), article.get("title", ""))
    name, credit, _ = FALLBACKS[key]
    candidates.append((IMAGES / name, "Иллюстративное фото: " + credit + ". Не место события"))
    for candidate, label in candidates:
        try:
            if isinstance(candidate, Path):
                content = candidate.read_bytes()
            else:
                response = requests.get(candidate, timeout=12, headers={"User-Agent": "WORLD NEWS/1.0"}, stream=True)
                response.raise_for_status()
                if int(response.headers.get("content-length") or 0) > 8_000_000:
                    continue
                content = response.raw.read(8_000_001)
                response.close()
                if len(content) > 8_000_000:
                    continue
            with Image.open(BytesIO(content)) as original:
                if original.width < 400 or original.height < 250:
                    continue
                image = ImageOps.exif_transpose(original).convert("RGB")
                image.thumbnail((1600, 1600))
                output = BytesIO()
                image.save(output, "JPEG", quality=85, optimize=True)
                output.seek(0)
                return output, label
        except (OSError, ValueError, requests.RequestException, UnidentifiedImageError):
            continue
    raise RuntimeError("No usable real photograph is available")
