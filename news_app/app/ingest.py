import re
from typing import Any

import requests
import trafilatura

import app.config as config
from app.cache import (
    get_cached_json,
    get_cached_text,
    make_hash_key,
    newsapi_query_key,
    set_cached_json,
    set_cached_text,
)
from app.db import article_exists, insert_article, insert_source

REQUEST_HEADERS = {"User-Agent": "WirelineNewsBot/0.2"}
NEWSAPI_CACHE_TTL_SECONDS = 900  # 15 minutes
SEEN_URL_TTL_SECONDS = 86400  # 24 hours
_CHARS_SUFFIX_RE = re.compile(r"\s*\[\+\d+\s+chars\]\s*$")


def _valid_image_url(url: str | None) -> str | None:
    """Return a cleaned http/https image URL without internal whitespace, or None."""
    if not url or not isinstance(url, str):
        return None
    cleaned = url.strip()
    if cleaned.startswith(("https://", "http://")) and not any(ch.isspace() for ch in cleaned):
        return cleaned
    return None


def extract_image_url(html: str, entry: Any) -> str | None:
    """Extract the best article image URL from NewsAPI payload or HTML metadata."""
    if isinstance(entry, dict):
        img = _valid_image_url(entry.get("urlToImage"))
        if img:
            return img

    if html:
        meta = trafilatura.extract_metadata(html)
        if meta is not None:
            img = _valid_image_url(getattr(meta, "image", None))
            if img:
                return img

    if isinstance(entry, dict):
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


def fetch_newsapi(endpoint: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch articles from NewsAPI with Redis caching to avoid repeat API calls."""
    if not config.NEWSAPI_KEY:
        raise ValueError("NEWSAPI_KEY is not configured in .env")

    cache_key = newsapi_query_key(endpoint, params)
    cached = get_cached_json(cache_key)
    if isinstance(cached, list):
        return cached

    url = f"{config.NEWSAPI_BASE_URL}/{endpoint.lstrip('/')}"
    resp = requests.get(
        url,
        params=params,
        headers={
            "X-Api-Key": config.NEWSAPI_KEY,
            "User-Agent": REQUEST_HEADERS["User-Agent"],
        },
        timeout=10,
    )
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, dict) or payload.get("status") != "ok":
        message = payload.get("message") if isinstance(payload, dict) else None
        raise RuntimeError(message or "NewsAPI request failed")

    articles = [a for a in payload.get("articles", []) if isinstance(a, dict)]
    set_cached_json(cache_key, articles, ttl=NEWSAPI_CACHE_TTL_SECONDS)
    return articles


def _fallback_snippet(item: dict[str, Any]) -> str:
    """Build a fallback body from NewsAPI description and content fields."""
    desc = str(item.get("description") or "").strip()
    content = _CHARS_SUFFIX_RE.sub("", str(item.get("content") or "").strip())
    if desc and content and content not in desc:
        return f"{desc}\n\n{content}".strip()
    return desc or content


def _extract_article_body_and_image(
    url: str,
    item: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Download article HTML when accessible, falling back to NewsAPI snippet."""
    html = ""
    extracted: str | None = None
    try:
        response = requests.get(url, timeout=8, headers=REQUEST_HEADERS)
        response.raise_for_status()
        content_type = str(response.headers.get("Content-Type") or "").lower()
        if not content_type or "html" in content_type or "xml" in content_type:
            html = response.text
            extracted = trafilatura.extract(html)
    except Exception:
        extracted = None

    image_url = extract_image_url(html, item)
    if extracted and len(extracted) >= 300:
        return extracted[:3000], image_url

    snippet = _fallback_snippet(item)
    if len(snippet) >= 100:
        return snippet[:3000], image_url
    return None, image_url


def _ingest_newsapi_article(item: dict[str, Any], category: str) -> bool:
    """Validate, extract, and save one NewsAPI article; return True if saved."""
    url = str(item.get("url") or "").strip()
    title = str(item.get("title") or "").strip()
    if not url or not title or title == "[Removed]":
        return False

    seen_key = make_hash_key("seen_url", url)
    if get_cached_text(seen_key) is not None or article_exists(url):
        set_cached_text(seen_key, "1", ttl=SEEN_URL_TTL_SECONDS)
        return False

    body, image_url = _extract_article_body_and_image(url, item)
    if not body:
        return False

    raw_source = item.get("source")
    source_info = raw_source if isinstance(raw_source, dict) else {}
    source_name = str(source_info.get("name") or "NewsAPI").strip() or "NewsAPI"
    slug = re.sub(r"[^a-z0-9]+", "-", source_name.lower()).strip("-") or "newsapi"
    source_id = insert_source(source_name, f"newsapi://{slug}", category)
    published_at = item.get("publishedAt")

    saved = insert_article(source_id, url, title, body, published_at, image_url)
    if saved:
        set_cached_text(seen_key, "1", ttl=SEEN_URL_TTL_SECONDS)
    return saved


def ingest_all() -> int:
    """Fetch articles from all configured NewsAPI topics and return count saved."""
    saved_count = 0
    for topic in config.NEWSAPI_TOPICS:
        try:
            articles = fetch_newsapi(topic["endpoint"], topic["params"])
            for item in articles:
                try:
                    if _ingest_newsapi_article(item, topic["category"]):
                        saved_count += 1
                except Exception as exc:
                    print(f"Failed article in {topic['name']}: {exc}")
        except Exception as exc:
            print(f"Failed NewsAPI topic {topic['name']}: {exc}")
    return saved_count


def search_newsapi(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Search NewsAPI /v2/everything with Redis caching and return normalized items."""
    cleaned = query.strip()[:200]
    if not cleaned:
        return []
    articles = fetch_newsapi(
        "everything",
        {
            "q": cleaned,
            "language": "en",
            "sortBy": "publishedAt",
            "pageSize": min(20, max(1, limit)),
        },
    )
    results: list[dict[str, Any]] = []
    for item in articles:
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title or not url or title == "[Removed]":
            continue
        raw_source = item.get("source")
        source_info = raw_source if isinstance(raw_source, dict) else {}
        source_name = str(source_info.get("name") or "NewsAPI").strip() or "NewsAPI"
        results.append(
            {
                "title": title,
                "description": str(item.get("description") or "").strip(),
                "url": url,
                "source_name": source_name,
                "image_url": _valid_image_url(item.get("urlToImage")) or "",
                "published_at": str(item.get("publishedAt") or ""),
            }
        )
    return results


def ingest_search_topic(query: str, limit: int = 5) -> int:
    """Fetch and store up to limit articles matching a search query for summarization."""
    cleaned = query.strip()[:200]
    if not cleaned or limit <= 0:
        return 0
    articles = fetch_newsapi(
        "everything",
        {
            "q": cleaned,
            "language": "en",
            "sortBy": "publishedAt",
            "pageSize": min(15, max(1, limit * 2)),
        },
    )
    saved = 0
    for item in articles:
        if saved >= limit:
            break
        try:
            if _ingest_newsapi_article(item, "World"):
                saved += 1
        except Exception as exc:
            print(f"Failed search ingest article: {exc}")
    return saved
