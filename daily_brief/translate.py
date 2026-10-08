"""Fill Chinese lines for English titles and summaries. Failures keep the English."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from dataclasses import replace
from pathlib import Path

from daily_brief.models import Item

PAIR = "en|zh-CN"


def contains_cjk(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def load_cache(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {str(key): str(value) for key, value in raw.items()} if isinstance(raw, dict) else {}


def save_cache(path: Path, cache: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_translation(text: str, timeout: float = 20) -> str:
    query = urllib.parse.urlencode({"q": text[:450], "langpair": PAIR})
    request = urllib.request.Request(
        f"https://api.mymemory.translated.net/get?{query}",
        headers={"User-Agent": "daily-brief/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    translated = str((payload.get("responseData") or {}).get("translatedText") or "").strip()
    status = int(payload.get("responseStatus") or 0)
    if status != 200 or not translated or "MYMEMORY WARNING" in translated.upper():
        raise ValueError("translation unavailable")
    return translated


def translate_one(text: str, cache: dict[str, str], fetch) -> str:
    cleaned = " ".join(text.split())
    if not cleaned or contains_cjk(cleaned):
        return cleaned
    cached = cache.get(cleaned)
    if cached:
        return cached
    translated = fetch(cleaned)
    if translated and translated != cleaned:
        cache[cleaned] = translated
    return translated


def translate_items(items: list[Item], cache_path: Path, fetch=fetch_translation, sleep_fn=time.sleep) -> tuple[list[Item], int]:
    cache = load_cache(cache_path)
    missed = 0
    done: list[Item] = []
    for item in items:
        title_zh = item.title
        summary_zh = item.summary
        try:
            if item.title and not contains_cjk(item.title):
                if item.title not in cache and " ".join(item.title.split()) not in cache:
                    sleep_fn(0.15)
                title_zh = translate_one(item.title, cache, fetch)
        except Exception:
            title_zh = ""
            missed += 1
        try:
            if item.summary and not contains_cjk(item.summary):
                key = " ".join(item.summary.split())
                if key not in cache:
                    sleep_fn(0.15)
                summary_zh = translate_one(item.summary, cache, fetch)
        except Exception:
            summary_zh = ""
            missed += 1
        done.append(replace(item, title_zh=title_zh, summary_zh=summary_zh))
    save_cache(cache_path, cache)
    return done, missed
