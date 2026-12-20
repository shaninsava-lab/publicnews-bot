"""Publish a multi-story WORLD NEWS video at a natural speaking pace."""
import asyncio
import calendar
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

FEEDS = [
    ("Россия", "РИА Новости", "https://ria.ru/export/rss2/archive/index.xml"),
    ("Россия", "ТАСС", "https://tass.ru/rss/v2.xml"),
    ("Мир", "Лента", "https://lenta.ru/rss/news"),
    ("Экономика", "РБК", "https://rssexport.rbc.ru/rbcnews/news/30/full.rss"),
    ("Технологии", "3DNews", "https://3dnews.ru/news/rss/"),
    ("Наука", "N+1", "https://nplus1.ru/rss"),
    ("Криптовалюты", "ForkLog", "https://forklog.com/feed"),
]
HISTORY = Path("video_history.json")


def collect(feed):
    import feedparser
    import requests
    from bs4 import BeautifulSoup
    category, source, url = feed
    found = []
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        for entry in feedparser.parse(response.content).entries[:40]:
            title = BeautifulSoup(entry.get("title", ""), "html.parser").get_text(" ", strip=True)
            summary = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text(" ", strip=True)
            link = entry.get("link", "")
            date = entry.get("published_parsed") or entry.get("updated_parsed")
            if not title or not date or not link.startswith("https://"):
                continue
            stamp = calendar.timegm(date)
            if not 0 <= time.time() - stamp < 24 * 3600:
                continue
            if summary.lower().startswith(title.lower()):
                summary = summary[len(title):].strip(" .:—-")
            summary = re.split(r"(?<=[.!?])\s+", summary)[0].strip()
            if len(summary) < 35:
                continue
            found.append(dict(title=title, summary=summary, link=link,
                              category=category, source=source, stamp=stamp))
    except Exception as exc:
        print("Feed unavailable:", source, type(exc).__name__)
    return found


def select_stories(articles, previous, limit=8):
    chosen, seen, sources = [], set(previous), {}
    previous_titles = [entry[6:] for entry in previous if entry.startswith("title:")]
    for item in sorted(articles, key=lambda a: a["stamp"], reverse=True):
        if item["link"] in seen or sources.get(item["source"], 0) >= 2:
            continue
        title = normalize_title(item["title"])
        if any(SequenceMatcher(None, title, old).ratio() > .82 for old in previous_titles):
            continue
        if any(SequenceMatcher(None, title, normalize_title(old["title"])).ratio() > .78
               for old in chosen):
            continue
        chosen.append(item)
        seen.add(item["link"])
        sources[item["source"]] = sources.get(item["source"], 0) + 1
        if len(chosen) == limit:
            break
    return chosen


def normalize_title(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold()))


def words(value, limit):
    pieces = value.split()
    return " ".join(pieces[:limit]) + ("…" if len(pieces) > limit else "")


def narration(stories):
    parts = []
    for i, item in enumerate(stories, 1):
        prefix = "WORLD NEWS. Коротко о главном. " if i == 1 else "Далее. "
        parts.append(prefix + f"Новость {i}. " + item["title"].rstrip(".!?")
                     + ". " + item["summary"].rstrip(".!?")
                     + ". Источник: " + item["source"] + ".")
    parts[-1] += " Это были главные новости. Подписывайтесь на WORLD NEWS."
    text = "\n\n".join(parts)
    for short, full in (("ИИ", "искусственный интеллект"), ("США", "Соединённые Штаты Америки"),
                        ("BTC", "биткоин"), ("ETH", "эфириум")):
        text = re.sub(r"\b" + short + r"\b", full, text)
    return text, parts


async def synthesize(text, rate="-15%"):
    import edge_tts
    # The free voice service sometimes closes word-timing requests before audio.
    # Sentence timing uses the same voice and gives us a caption fallback.
    for attempt, boundary in enumerate(("WordBoundary", "SentenceBoundary",
                                        "SentenceBoundary", "SentenceBoundary")):
        try:
            Path("voice.mp3").unlink(missing_ok=True)
            Path("voice.jsonl").unlink(missing_ok=True)
            await edge_tts.Communicate(text, "ru-RU-SvetlanaNeural", rate=rate,
                                       boundary=boundary).save(
                "voice.mp3", "voice.jsonl")
            if (Path("voice.mp3").stat().st_size > 1000
                    and Path("voice.jsonl").stat().st_size > 0):
                print("Voice timing:", boundary)
                return
        except Exception as exc:
            print("Female voice unavailable:", type(exc).__name__)
        await asyncio.sleep(3 * (attempt + 1))
    raise RuntimeError("Female narration failed after four attempts")


def srt_time(seconds):
    millis = round(seconds * 1000)
    hours, remainder = divmod(millis, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def make_subtitles(metadata=Path("voice.jsonl"), output=Path("voice.srt")):
    """Group speech word boundaries into short, readable captions."""
    ticks_per_second = 10_000_000
    boundaries, sentences = [], []
    for line in metadata.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("text", "").strip() and event.get("type") in (
                "WordBoundary", "SentenceBoundary"):
            entry = (event["offset"] / ticks_per_second,
                     (event["offset"] + event["duration"]) / ticks_per_second,
                     event["text"].strip())
            (boundaries if event["type"] == "WordBoundary" else sentences).append(entry)
    if not boundaries:
        for start, end, sentence in sentences:
            pieces = sentence.split()
            weights = [max(1, len(piece)) for piece in pieces]
            total = sum(weights)
            elapsed = 0
            for piece, weight in zip(pieces, weights):
                word_start = start + (end - start) * elapsed / total
                elapsed += weight
                word_end = start + (end - start) * elapsed / total
                boundaries.append((word_start, word_end, piece))
    if not boundaries:
        raise RuntimeError("Voice service returned no timings for subtitles")

    cues, group = [], []
    for word in boundaries:
        candidate = " ".join(entry[2] for entry in group + [word])
        if group and (len(group) >= 7 or len(candidate) > 48
                      or (len(group) >= 3 and word[1] - group[0][0] > 3.5)):
            cues.append(group)
            group = []
        group.append(word)
        if word[2].endswith((".", "!", "?")):
            cues.append(group)
            group = []
    if group:
        cues.append(group)

    lines = []
    for index, group in enumerate(cues, 1):
        start = max(0, group[0][0])
        end = max(start + .25, group[-1][1])
        # Leave a small reading window while avoiding overlap with the next cue.
        if index < len(cues):
            end = min(max(end, start + .55), cues[index][0][0] - .02)
        text = " ".join(word[2] for word in group)
        lines.append(f"{index}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Timed subtitles:", len(cues), "captions")


def wrap(draw, value, font, width, limit):
    lines, line = [], ""
    for word in value.split():
        trial = (line + " " + word).strip()
        if line and draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    visible = lines[:limit]
    if len(lines) > limit and visible:
        while visible[-1] and draw.textlength(visible[-1] + "…", font=font) > width:
            visible[-1] = visible[-1][:-1]
        visible[-1] += "…"
    return visible


def make_slide(item, index, total):
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (1080, 1920), "#09172b")
    draw = ImageDraw.Draw(image)
    for y in range(1920):
        draw.line((0, y, 1080, y), fill=(9 + y // 150, 23 + y // 90, 43 + y // 60))
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    large = ImageFont.truetype(font_path, 65)
    medium = ImageFont.truetype(font_path, 48)
    small = ImageFont.truetype(font_path, 32)
    draw.rectangle((0, 0, 1080, 225), fill="#c91e36")
    draw.text((60, 70), "WORLD NEWS", font=large, fill="white")
    draw.text((65, 310), f"НОВОСТЬ {index} / {total}", font=medium, fill="#d7e5f5")
    draw.rounded_rectangle((60, 420, 1020, 1380), radius=28, fill="#142a48")
    draw.text((105, 485), item["category"].upper(), font=medium, fill="#ff6b7e")
    y = 610
    for line in wrap(draw, item["title"], large, 870, 6):
        draw.text((105, y), line, font=large, fill="white")
        y += 90
    draw.rounded_rectangle((60, 1435, 1020, 1695), radius=28, fill="#142a48")
    draw.rectangle((65, 1730, 1015, 1750), fill="#294361")
    draw.rectangle((65, 1730, 65 + round(950 * index / total), 1750), fill="#ff5369")
    draw.text((65, 1800), "Источник: " + item["source"], font=small, fill="#b6d0e8")
    draw.text((65, 1860), "@publicnewsworl", font=small, fill="white")
    path = Path(f"slide-{index:02d}.png")
    image.save(path)
    return path


def audio_duration():
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=noprint_wrappers=1:nokey=1", "voice.mp3"],
                           check=True, capture_output=True, text=True)
    return float(probe.stdout.strip())


def render_video(stories, parts, audio_seconds):
    # Preserve the presenter's natural pace; the finished clip follows the voice.
    video_seconds = audio_seconds + 2
    total_weight = sum(len(part) for part in parts)
    slides = [make_slide(item, i, len(stories)) for i, item in enumerate(stories, 1)]
    with Path("slides.txt").open("w", encoding="utf-8") as playlist:
        for slide, part in zip(slides, parts):
            playlist.write(f"file '{slide}'\nduration {video_seconds * len(part) / total_weight:.3f}\n")
        playlist.write(f"file '{slides[-1]}'\n")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "slides.txt",
        "-i", "voice.mp3", "-filter:a", "apad", "-t", f"{video_seconds:.2f}",
        "-vf", "subtitles=voice.srt:force_style='FontName=DejaVu Sans,FontSize=48,"
               "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,"
               "Shadow=0,Alignment=2,MarginL=100,MarginR=100,MarginV=310'",
        "-r", "15", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
        "-c:a", "aac", "-b:a", "128k", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "news.mp4",
    ], check=True)


def companion_text(stories):
    blocks = [f'{i}. {item["category"]}: {item["title"]}\n'
              f'{item["summary"]}\nИсточник: {item["source"]}\n{item["link"]}'
              for i, item in enumerate(stories, 1)]
    return (f'📰 WORLD NEWS | {len(stories)} новостей\n\n'
            + '\n\n'.join(blocks)
            + '\n\n🌐 https://shaninsava-lab.github.io/publicnews-bot/')


def split_companion(message, limit=3800):
    """Keep every headline and summary within Telegram's message size limit."""
    chunks = []
    while len(message) > limit:
        cut = message.rfind('\n\n', 0, limit)
        if cut < limit // 2:
            cut = message.rfind(' ', 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(message[:cut].rstrip())
        message = message[cut:].lstrip()
    if message:
        chunks.append(message)
    return chunks


def publish(stories):
    import requests
    caption = (f'🎬 WORLD NEWS | {len(stories)} новостей\n'
               'Полный текст и источники — в сообщении под видео.')
    bulletin = companion_text(stories)
    Path('bulletin.txt').write_text(bulletin + '\n', encoding='utf-8')
    token = os.environ["BOT_TOKEN"]
    with Path("news.mp4").open("rb") as video:
        response = requests.post(f"https://api.telegram.org/bot{token}/sendVideo",
                                 data={"chat_id": "@publicnewsworl", "caption": caption,
                                       "supports_streaming": "true"},
                                 files={"video": video}, timeout=150)
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError("Telegram rejected video")
    previous = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    published = [entry for item in stories for entry in
                 (item["link"], "title:" + normalize_title(item["title"]))]
    HISTORY.write_text(json.dumps((previous + published)[-600:],
                                  ensure_ascii=False), encoding="utf-8")
    Path("source.txt").write_text("\n".join(item["title"] + " — " + item["link"] for item in stories),
                                  encoding="utf-8")
    reply_to = result.get('result', {}).get('message_id')
    if not reply_to:
        raise RuntimeError('Telegram did not return the video message ID')
    for chunk in split_companion(bulletin):
        text_response = requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            data={'chat_id': '@publicnewsworl', 'text': chunk,
                  'reply_parameters': json.dumps({'message_id': reply_to}),
                  'link_preview_options': json.dumps({'is_disabled': True})},
            timeout=30)
        text_response.raise_for_status()
        text_result = text_response.json()
        if not text_result.get('ok'):
            raise RuntimeError('Telegram rejected the companion text')
        reply_to = text_result.get('result', {}).get('message_id', reply_to)
    print('Companion text published:', len(bulletin), 'characters')


def main():
    previous = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    with ThreadPoolExecutor(max_workers=len(FEEDS)) as pool:
        articles = [article for group in pool.map(collect, FEEDS) for article in group]
    stories = select_stories(articles, previous)
    if len(stories) < 5:
        print("Fewer than five distinct fresh stories; no video published")
        return
    text, parts = narration(stories)
    asyncio.run(synthesize(text, "-15%"))
    seconds = audio_duration()
    print("Narration:", len(stories), "stories,", len(text.split()), "words,", round(seconds, 1), "seconds")
    make_subtitles()
    render_video(stories, parts, seconds)
    publish(stories)
    print("Video published at natural speaking pace")


if __name__ == "__main__":
    main()
