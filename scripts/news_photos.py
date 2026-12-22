"""Use a scene photo only when its caption explicitly connects it to the event."""

import hashlib
import html
from io import BytesIO
import ipaddress
import re
import textwrap
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


BASE = "https://shaninsava-lab.github.io/publicnews-bot/"
SITE = Path(__file__).resolve().parents[1] / "site"
EVENT_CAPTION = re.compile(
    r"(?:фото|снимок|кадр|фотография).{0,45}(?:с места (?:событи|происшеств|авари|пожар|атак|взрыв|матч|митинг)|во время (?:событи|матч|заседан|выступлен|церемони|концерт))",
    re.I,
)


def card_url(title, category, source_url=""):
    key = source_url or category + "\0" + title
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:20]
    return BASE + "cards/" + digest + ".svg"


def fallback(category="", title="", source_url=""):
    url = card_url(title, category, source_url)
    return {
        "image": url,
        "card": url,
        "image_kind": "card",
        "image_credit": "Карточка WORLD NEWS",
        "image_credit_url": BASE,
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


def _event_candidate(url, caption, title):
    url = safe_photo_url(url)
    caption = BeautifulSoup(str(caption or ""), "html.parser").get_text(" ", strip=True)
    if not url or not EVENT_CAPTION.search(caption):
        return None
    if re.search(r"\b(?:ии|ai|gemini|midjourney|нейросет\w*|сгенерирован\w*|иллюстративн\w*|архивн\w*)\b", caption, re.I):
        return None
    title_words = {word[:6] for word in re.findall(r"[А-Яа-яЁёA-Za-z]{5,}", title.lower())}
    caption_words = {word[:6] for word in re.findall(r"[А-Яа-яЁёA-Za-z]{5,}", caption.lower())}
    if len(title_words.intersection(caption_words)) < min(2, len(title_words)):
        return None
    return url, caption


def rss_photo(entry, title):
    """A URL alone does not establish when or where a photograph was taken."""
    for key in ("media_content", "media_thumbnail", "enclosures"):
        for media in entry.get(key, []) or []:
            if str(media.get("type", "")).startswith("video/"):
                continue
            caption = " ".join(str(media.get(k, "")) for k in ("title", "description", "caption"))
            found = _event_candidate(media.get("url") or media.get("href"), caption, title)
            if found:
                return found
    for key in ("summary", "description"):
        soup = BeautifulSoup(entry.get(key, "") or "", "html.parser")
        for image in soup.select("img[src]"):
            figure = image.find_parent("figure")
            caption = " ".join(filter(None, (image.get("alt"), figure.get_text(" ", strip=True) if figure else "")))
            found = _event_candidate(image.get("src"), caption, title)
            if found:
                return found
    return None


def article_photo(entry, category, title, source, source_url):
    card = fallback(category, title, source_url)
    found = rss_photo(entry, title)
    if not found:
        return card
    url, caption = found
    return {
        **card,
        "image": url,
        "image_kind": "event",
        "image_credit": "Фото с места события: «" + source + "»",
        "image_credit_url": source_url,
        "image_evidence": caption,
    }


def _card_lines(title):
    lines = textwrap.wrap(" ".join(title.split()), width=39, break_long_words=False, break_on_hyphens=False)
    if len(lines) > 5:
        lines = lines[:5]
        lines[-1] = lines[-1].rstrip(" .,;:") + "…"
    return lines or ["Новости дня"]


def card_svg(article):
    """Small, self-contained card for site and archived article pages."""
    title = str(article.get("title") or "Новости дня")
    category = str(article.get("cat") or "НОВОСТИ")
    source = str(article.get("source") or "WORLD NEWS")
    date = str(article.get("date") or "")
    headline = "".join(
        f'<text x="72" y="{275 + index * 68}" class="headline">{html.escape(line)}</text>'
        for index, line in enumerate(_card_lines(title))
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720" role="img" aria-label="Новостная карточка WORLD NEWS: {html.escape(title, quote=True)}">
<defs><linearGradient id="bg" x2="1" y2="1"><stop stop-color="#102137"/><stop offset="1" stop-color="#20506a"/></linearGradient></defs>
<rect width="1280" height="720" fill="url(#bg)"/>
<path d="M0 0h1280v10H0z" fill="#e84855"/>
<circle cx="1110" cy="360" r="350" fill="none" stroke="#ffffff" stroke-opacity=".09" stroke-width="2"/>
<circle cx="1110" cy="360" r="260" fill="none" stroke="#ffffff" stroke-opacity=".09" stroke-width="2"/>
<rect x="65" y="48" width="453" height="89" fill="#d82e46"/>
<text x="87" y="109" class="brand">WORLD NEWS</text>
<text x="72" y="204" class="category">{html.escape(category.upper())}</text>
<rect x="0" y="612" width="1280" height="108" fill="#09192c"/>
<rect x="0" y="612" width="1280" height="5" fill="#e84855"/>
<text x="72" y="660" class="footer">{html.escape(source)}</text>
<text x="72" y="694" class="date">{html.escape(date)}</text>
<text x="1010" y="670" class="mark">@publicnewsworl</text>
{headline}
<style>.brand{{fill:#fff;font:900 59px Arial,sans-serif;letter-spacing:-3px}}.category{{fill:#ffaab2;font:700 28px Arial,sans-serif;letter-spacing:3px}}.headline{{fill:#fff;font:700 49px Arial,sans-serif}}.footer{{fill:#fff;font:700 25px Arial,sans-serif}}.date{{fill:#b9cedc;font:20px Arial,sans-serif}}.mark{{fill:#b9cedc;font:18px Arial,sans-serif}}</style>
</svg>'''


def write_card(article, directory=None):
    directory = directory or SITE / "cards"
    directory.mkdir(parents=True, exist_ok=True)
    name = card_url(article["title"], article["cat"], article["link"]).rsplit("/", 1)[-1]
    (directory / name).write_text(card_svg(article), encoding="utf-8")


def card_jpeg(article):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1280, 720), "#102137")
    draw = ImageDraw.Draw(image)
    for x in range(0, 1280, 80):
        draw.line((x, 0, x, 610), fill="#1c334b", width=1)
    for y in range(0, 610, 80):
        draw.line((0, y, 1280, y), fill="#1c334b", width=1)
    for radius in (180, 260, 350):
        draw.ellipse((1110-radius, 360-radius, 1110+radius, 360+radius), outline="#31516b", width=2)
    draw.rectangle((0, 0, 1280, 10), fill="#e84855")
    draw.rectangle((0, 610, 1280, 720), fill="#09192c")
    draw.rectangle((0, 610, 1280, 616), fill="#e84855")
    draw.rectangle((65, 48, 518, 137), fill="#d82e46")
    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
    ]

    def font(size):
        for path in font_paths:
            if Path(path).exists():
                return ImageFont.truetype(path, size)
        return ImageFont.load_default()

    draw.text((88, 54), "WORLD NEWS", font=font(59), fill="white")
    draw.text((72, 173), str(article.get("cat") or "НОВОСТИ").upper(), font=font(29), fill="#ffb6be")
    headline_font = font(49)
    lines = []
    current = ""
    for word in str(article.get("title") or "Новости дня").split():
        candidate = (current + " " + word).strip()
        if current and draw.textlength(candidate, font=headline_font) > 1110:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > 5:
        lines = lines[:5]
        last = lines[-1].rstrip(" .,;:")
        while last and draw.textlength(last + "…", font=headline_font) > 1110:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    for index, line in enumerate(lines or ["Новости дня"]):
        draw.text((72, 246 + index * 66), line, font=headline_font, fill="white")
    draw.text((72, 635), str(article.get("source") or "WORLD NEWS")[:55], font=font(24), fill="white")
    draw.text((72, 675), "@publicnewsworl", font=font(20), fill="#b9cedc")
    output = BytesIO()
    image.save(output, "JPEG", quality=88, optimize=True)
    output.seek(0)
    return output


def telegram_photo(article):
    """Return a scene photo with evidence, or render our own news card."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if article.get("image_kind") == "event" and article.get("image_evidence") and safe_photo_url(article.get("image")):
        response = None
        try:
            response = requests.get(article["image"], timeout=12, headers={"User-Agent": "WORLD NEWS/1.0"}, stream=True)
            response.raise_for_status()
            if int(response.headers.get("content-length") or 0) <= 8_000_000:
                content = response.raw.read(8_000_001)
                if len(content) <= 8_000_000:
                    with Image.open(BytesIO(content)) as original:
                        if original.width >= 400 and original.height >= 250:
                            image = ImageOps.exif_transpose(original).convert("RGB")
                            image.thumbnail((1600, 1600))
                            output = BytesIO()
                            image.save(output, "JPEG", quality=85, optimize=True)
                            output.seek(0)
                            print("Telegram visual: event photo")
                            return output, article.get("image_credit", "Фото с места события")
        except (OSError, ValueError, requests.RequestException, UnidentifiedImageError):
            pass
        finally:
            if response is not None:
                response.close()
    print("Telegram visual: WORLD NEWS card")
    return card_jpeg(article), "Новостная карточка WORLD NEWS · фото с места события не подтверждено"
