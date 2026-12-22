"""Merge publication history with the latest branch before pushing it."""

import json
import subprocess
import sys
import time
from pathlib import Path


def git(*args):
    subprocess.run(["git", *args], check=True)


def read(path):
    file = Path(path)
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else []


def merge(old, new, limit):
    unique = {}
    for item in [*old, *new]:
        key = json.dumps(item, sort_keys=True, ensure_ascii=False)
        unique.pop(key, None)
        unique[key] = item
    return list(unique.values())[-limit:]


paths = sys.argv[1:]
if not paths:
    raise SystemExit("Specify a history file")

local = {path: read(path) for path in paths}
limits = {path: 20000 if path == "published.json" else 600 if path == "video_history.json" else 200 for path in paths}
git("config", "user.name", "World News Bot")
git("config", "user.email", "news-bot@users.noreply.github.com")

for attempt in range(5):
    git("fetch", "origin", "main")
    git("reset", "--hard", "origin/main")
    for path in paths:
        Path(path).write_text(
            json.dumps(merge(read(path), local[path], limits[path]), ensure_ascii=False),
            encoding="utf-8",
        )
    git("add", *paths)
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode == 0:
        print("History already saved")
        break
    git("commit", "-m", "Update publication history")
    if subprocess.run(["git", "push", "origin", "HEAD:main"]).returncode == 0:
        print("History saved")
        break
    time.sleep(attempt + 1)
else:
    raise SystemExit("Could not save history after five attempts")
