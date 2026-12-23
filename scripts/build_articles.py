"""Build a readable WORLD NEWS page for every item in the current feed."""

import hashlib
import html
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from news_photos import fallback, safe_photo_url, write_card


SITE = Path(__file__).resolve().parents[1] / "site"
BASE = "https://shaninsava-lab.github.io/publicnews-bot/"
ARCHIVE_LIMIT = 3000


def escaped(value):
    return html.escape(str(value or ""), quote=True)


def article_url(source_url):
    digest = hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:20]
    return f"{BASE}articles/{digest}.html"


def previous_archive():
    request = Request(BASE + "archive.json", headers={"User-Agent": "WORLD NEWS/1.0"})
    try:
        with urlopen(request, timeout=12) as response:
            data = json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return []
        raise
    if not isinstance(data, list):
        raise ValueError("Published archive has an unexpected format")
    return data[:ARCHIVE_LIMIT]


def paragraphs(description):
    sentences = re.split(r"(?<=[.!?…])\s+(?=[А-ЯЁA-Z0-9«\"(])", description.strip())
    groups = []
    current = []
    length = 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and length + words > 65:
            groups.append(" ".join(current))
            current, length = [], 0
        current.append(sentence)
        length += words
    if current:
        groups.append(" ".join(current))
    return "".join(f"<p>{escaped(group)}</p>" for group in groups)


def related_stories(article, all_articles):
    def title_words(item):
        return {word[:6] for word in re.findall(r"[А-Яа-яЁёA-Za-z]{5,}", item["title"].lower())}

    terms = title_words(article)
    candidates = [item for item in all_articles if item["link"] != article["link"]]
    related = sorted(
        candidates,
        key=lambda item: (
            len(terms & title_words(item)) * 10 + (item["cat"] == article["cat"]),
            item["stamp"],
        ),
        reverse=True,
    )[:4]
    return "".join(
        f'<a class="related-item" href="{escaped(item["page"])}">'
        f'<span>{escaped(item["cat"])}</span><strong>{escaped(item["title"])}</strong>'
        f'<small>{escaped(item["source"])} · {escaped(item["date"])}</small></a>'
        for item in related
    )


def build_page(article, all_articles):
    title = escaped(article["title"])
    category = escaped(article["cat"])
    source = escaped(article["source"])
    source_url = escaped(article["link"])
    page_url = escaped(article["page"])
    date = escaped(article["date"])
    description = article.get("desc", "").strip()
    meta_description = escaped((description or article["title"])[:180])
    if description:
        body = paragraphs(description)
    else:
        body = '<p>Источник опубликовал сообщение без подробного описания. Дополнительные сведения можно прочитать в исходном материале.</p>'
    card = fallback(article["cat"], article["title"], article["link"])
    is_event = article.get("image_kind") == "event" and article.get("image_evidence") and safe_photo_url(article.get("image"))
    image = escaped(article["image"] if is_event else card["image"])
    social_image = image if is_event else BASE + "images/news-card.jpg"
    fallback_image = escaped(card["image"])
    published = datetime.fromtimestamp(int(article["stamp"]), ZoneInfo("Europe/Moscow")).isoformat()
    structured = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "mainEntityOfPage": {"@type": "WebPage", "@id": article["page"]},
        "headline": article["title"],
        "description": (description or article["title"])[:500],
        "datePublished": published,
        "inLanguage": "ru",
        "articleSection": article["cat"],
        "publisher": {"@type": "Organization", "name": "WORLD NEWS", "url": BASE},
        "isBasedOn": article["link"],
    }
    if is_event:
        structured["image"] = article["image"]
    structured_json = json.dumps(structured, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    share_url = "https://t.me/share/url?url=" + quote(article["page"], safe="") + "&text=" + quote(article["title"], safe="")
    if is_event:
        credit_url = escaped(article.get("image_credit_url") or article["link"])
        credit = escaped(article.get("image_credit") or article["source"])
        caption = f'Фото с места события · <a href="{credit_url}" target="_blank" rel="noopener noreferrer">{credit}</a>'
    else:
        caption = "Новостная карточка WORLD NEWS · Фото с места события не подтверждено"
    visual = (
        f'<figure class="article-photo"><img src="{image}" data-fallback="{fallback_image}" '
        f'alt="{"Фото с места события" if is_event else "Новостная карточка"}: {title}" fetchpriority="high">'
        f'<figcaption>{caption}</figcaption></figure>'
    )
    related = related_stories(article, all_articles)
    return f'''<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#101d2d">
<title>{title} — WORLD NEWS</title>
<meta name="description" content="{meta_description}">
<link rel="canonical" href="{page_url}">
<link rel="icon" type="image/svg+xml" href="../favicon.svg">
<link rel="stylesheet" href="../article.css?v=20261223-share">
<meta property="og:type" content="article">
<meta property="og:site_name" content="WORLD NEWS">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{meta_description}">
<meta property="og:url" content="{page_url}">
<meta property="og:image" content="{social_image}">
<meta property="article:published_time" content="{escaped(published)}">
<script type="application/ld+json">{structured_json}</script>
</head>
<body>
<header><div class="wrap top"><a class="brand" href="../">WORLD <span>NEWS.</span></a><a class="back" href="../">← К ленте</a></div></header>
<main class="wrap">
  <nav class="breadcrumbs" aria-label="Навигация"><a href="../">Главная</a><span aria-hidden="true">/</span><span>{category}</span></nav>
  <article class="article-layout">
    <div class="article-main">
      <div class="kicker">WORLD NEWS / {category}</div>
      <h1>{title}</h1>
      <div class="article-meta"><span>{source}</span><time datetime="{escaped(published)}">{date}</time></div>
      {visual}
      <div class="article-body"><h2>Что известно</h2>{body}</div>
      <div class="article-actions" aria-label="Поделиться новостью"><span>Поделиться новостью</span><a href="{escaped(share_url)}" target="_blank" rel="noopener noreferrer">Отправить в Telegram ↗</a><button type="button" id="copy-article-link" aria-live="polite">Скопировать ссылку</button></div>
      <div class="source-box"><span>Первоисточник</span><p>Материал подготовлен по сообщению «{source}». Доступные подробности и обновления опубликованы у источника.</p><a href="{source_url}" target="_blank" rel="noopener noreferrer">Читать оригинал ↗</a></div>
    </div>
    <aside class="article-aside"><div class="aside-heading">Ещё по теме</div>{related}</aside>
  </article>
  <div class="return-link"><a href="../">← Вернуться ко всем новостям</a></div>
</main>
<footer><div class="wrap">© WORLD NEWS · Время публикации — МСК · <a href="../about.html">О проекте</a></div></footer>
<script src="../photo-fallback.js" defer></script>
<script>document.getElementById("copy-article-link").addEventListener("click",async function(){{try{{await navigator.clipboard.writeText(document.querySelector('link[rel="canonical"]').href);this.textContent="Ссылка скопирована"}}catch{{this.textContent="Скопируйте адрес из строки браузера"}}}});</script>
</body>
</html>
'''


def main():
    current = json.loads((SITE / "news.json").read_text(encoding="utf-8"))
    if not isinstance(current, list) or not current:
        raise ValueError("The news feed is empty")
    previous = previous_archive()
    known = {item.get("link") for item in previous if isinstance(item, dict)}
    new_urls = [item["page"] for item in current if item["link"] not in known]
    articles = []
    seen = set()
    for item in current + previous:
        if not isinstance(item, dict) or not isinstance(item.get("link"), str):
            continue
        if item["link"] in seen:
            continue
        if item.get("page") != article_url(item["link"]):
            continue
        if not all(key in item for key in ("title", "cat", "source", "date", "stamp", "desc")):
            continue
        card = fallback(item["cat"], item["title"], item["link"])
        item["card"] = card["card"]
        if item.get("image_kind") != "event" or not item.get("image_evidence") or not safe_photo_url(item.get("image")):
            item.update(card)
            item.pop("image_evidence", None)
        articles.append(item)
        seen.add(item["link"])
        if len(articles) >= ARCHIVE_LIMIT:
            break
    if len(articles) < len(current):
        raise ValueError("Some current articles did not pass validation")

    output = SITE / "articles"
    output.mkdir(exist_ok=True)
    cards = SITE / "cards"
    cards.mkdir(exist_ok=True)
    for old in output.glob("*.html"):
        old.unlink()
    for old in cards.glob("*.svg"):
        old.unlink()
    for article in articles:
        source_url = article.get("link", "")
        parsed = urlparse(source_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Unexpected source URL")
        if article.get("page") != article_url(source_url):
            raise ValueError("Article URL does not match the source")
        filename = article["page"].rsplit("/", 1)[-1]
        write_card(article, cards)
        (output / filename).write_text(build_page(article, current), encoding="utf-8")

    (SITE / "archive.json").write_text(json.dumps(articles, ensure_ascii=False), encoding="utf-8")
    (SITE / "new_articles.json").write_text(json.dumps(new_urls, ensure_ascii=False), encoding="utf-8")
    sitemap = SITE / "sitemap.xml"
    text = sitemap.read_text(encoding="utf-8")
    if text.count("</urlset>") != 1:
        raise ValueError("Sitemap closing tag is missing")
    entries = "".join(
        f'  <url><loc>{escaped(item["page"])}</loc><lastmod>'
        f'{datetime.fromtimestamp(int(item["stamp"]), ZoneInfo("Europe/Moscow")).date().isoformat()}'
        '</lastmod></url>\n'
        for item in articles
    )
    sitemap.write_text(text.replace("</urlset>", entries + "</urlset>"), encoding="utf-8")
    print("Individual news pages:", len(articles), "new:", len(new_urls))


if __name__ == "__main__":
    main()
