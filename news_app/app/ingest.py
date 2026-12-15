from typing import Any

import feedparser
import requests
import trafilatura

from app.config import FEEDS
from app.db import article_exists, insert_article, insert_source

REQUEST_HEADERS = {"User-Agent": "NewsSummaryBot/0.1"}


def _valid_image_url(url: str | None) -> str | None:
    """Return a cleaned http/https image URL, or None if invalid."""
    if not url or not isinstance(url, str):
        return None
    cleaned = url.strip()
    if cleaned.startswith(("https://", "http://")):
        return cleaned
    return None


def extract_image_url(html: str, entry: Any) -> str | None:
    """Extract the best article image URL from HTML metadata or RSS entry fields."""
    meta = trafilatura.extract_metadata(html)
    if meta is not None:
        img = _valid_image_url(getattr(meta, "image", None))
        if img:
            return img

    for key, attr in (
        ("media_content", "url"),
        ("media_thumbnail", "url"),
        ("enclosures", "href"),
    ):
        items = entry.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    img = _valid_image_url(item.get(attr) or item.get("url"))
                    if img:
                        return img
    return None


def _ingest_entry(source_id: int, entry: Any) -> bool:
    """Download, extract, and save one feed entry; return True if saved."""
    link = entry.get("link")
    title = entry.get("title")
    if not link or not title:
        return False
    if article_exists(link):
        return False

    response = requests.get(link, timeout=10, headers=REQUEST_HEADERS)
    response.raise_for_status()

    text = trafilatura.extract(response.text)
    if text is None or len(text) < 300:
        return False

    body = text[:3000]
    published_at = entry.get("published") or entry.get("updated")
    image_url = extract_image_url(response.text, entry)
    return insert_article(source_id, link, title, body, published_at, image_url)


def ingest_all() -> int:
    """Fetch articles from all configured RSS feeds and return the count saved."""
    saved_count = 0
    for feed in FEEDS:
        try:
            source_id = insert_source(feed["name"], feed["url"], feed["category"])
            feed_resp = requests.get(feed["url"], timeout=10, headers=REQUEST_HEADERS)
            feed_resp.raise_for_status()
            parsed = feedparser.parse(feed_resp.content)
            for entry in parsed.entries[:10]:
                try:
                    if _ingest_entry(source_id, entry):
                        saved_count += 1
                except Exception as exc:
                    print(f"Failed article in {feed['name']}: {exc}")
        except Exception as exc:
            print(f"Failed feed {feed['name']}: {exc}")
    return saved_count
