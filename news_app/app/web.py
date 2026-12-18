from datetime import datetime
import json
from pathlib import Path
from typing import Any

from flask import Flask, abort, jsonify, make_response, render_template, request, url_for

from app.cache import (
    cache_status,
    feed_page_key,
    get_cached_json,
    get_feed_version,
    set_cached_json,
    story_detail_key,
)
from app.db import get_story, get_story_articles, list_stories

PAGE_SIZE = 8
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
app = Flask(__name__, template_folder=str(TEMPLATE_DIR))


@app.context_processor
def inject_edition_date() -> dict[str, str]:
    """Provide the current edition date string to all templates."""
    return {"edition_date": datetime.now().strftime("%a, %d %b %Y")}


def _safe_image_url(url: str | None) -> str:
    """Return an http/https image URL or an empty string."""
    if url and isinstance(url, str) and url.startswith(("https://", "http://")):
        return url
    return ""


def _build_source_index(
    articles: list[Any],
    id_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Build numbered source items and a map from article IDs like 'a1' to 1-based numbers."""
    article_id_to_num: dict[int, int] = {}
    sources: list[dict[str, Any]] = []
    for num, art in enumerate(articles, start=1):
        art_id = int(art["id"])
        article_id_to_num[art_id] = num
        sources.append(
            {
                "num": num,
                "source_name": art["source_name"],
                "title": art["title"],
                "url": art["url"],
            }
        )

    aid_to_num: dict[str, int] = {}
    for aid, art_id in id_map.items():
        if int(art_id) in article_id_to_num:
            aid_to_num[aid] = article_id_to_num[int(art_id)]
    return sources, aid_to_num


def _serialize_story_card(row: Any) -> dict[str, Any] | None:
    """Serialize a story row into a card dictionary, or None on bad JSON."""
    try:
        summary = json.loads(row["summary_json"])
    except (TypeError, json.JSONDecodeError):
        return None
    story_id = int(row["id"])
    return {
        "id": story_id,
        "url": url_for("story_detail", story_id=story_id),
        "headline": summary.get("headline") or row["title"] or "Untitled story",
        "tldr": summary.get("tldr", ""),
        "category": row["category"] or "",
        "article_count": int(row["article_count"] or 0),
        "last_updated": row["last_updated"] or "",
        "image_url": _safe_image_url(row["image_url"]),
    }


def _load_story_page(
    limit: int,
    offset: int,
) -> tuple[list[dict[str, Any]], bool, int, str]:
    """Load one page of summarized story cards, using Redis cache when available."""
    version = get_feed_version()
    key = feed_page_key(version, limit, offset)
    cached = get_cached_json(key)
    if isinstance(cached, dict) and isinstance(cached.get("stories"), list):
        return (
            cached["stories"],
            bool(cached.get("has_more", False)),
            int(cached.get("next_offset", offset)),
            "HIT",
        )

    rows = list_stories(limit + 1, offset=offset)
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    cards = [card for row in page_rows if (card := _serialize_story_card(row)) is not None]
    next_offset = offset + len(page_rows)
    payload = {
        "stories": cards,
        "has_more": has_more,
        "next_offset": next_offset,
    }
    stored = set_cached_json(key, payload)
    return cards, has_more, next_offset, ("MISS" if stored else "BYPASS")


def _load_story_detail(
    story_id: int,
) -> tuple[dict[str, Any], list[dict[str, Any]], str] | None:
    """Load a story detail payload and sources, using Redis cache when available."""
    version = get_feed_version()
    key = story_detail_key(version, story_id)
    cached = get_cached_json(key)
    if isinstance(cached, dict) and isinstance(cached.get("story"), dict):
        return cached["story"], cached.get("sources", []), "HIT"

    row = get_story(story_id)
    if row is None or not row["summary_json"]:
        return None

    try:
        summary = json.loads(row["summary_json"])
    except (TypeError, json.JSONDecodeError):
        return None

    articles = get_story_articles(story_id)
    id_map = summary.get("id_map", {})
    if not isinstance(id_map, dict):
        id_map = {}
    sources, aid_to_num = _build_source_index(articles, id_map)

    bullets: list[dict[str, Any]] = []
    for item in summary.get("bullets", []):
        if isinstance(item, dict):
            text = str(item.get("text", ""))
            raw_sources = item.get("sources", [])
        else:
            text = str(item)
            raw_sources = []
        nums: list[int] = []
        for aid in raw_sources:
            if aid in aid_to_num:
                nums.append(aid_to_num[aid])
            elif isinstance(aid, str) and aid.startswith("a") and aid[1:].isdigit():
                idx = int(aid[1:])
                if 1 <= idx <= len(sources):
                    nums.append(idx)
        bullets.append({"text": text, "source_nums": nums})

    disagreements = [str(d) for d in summary.get("disagreements", []) if d]
    story_data = {
        "id": int(row["id"]),
        "headline": summary.get("headline") or row["title"] or "Untitled story",
        "tldr": summary.get("tldr", ""),
        "category": row["category"] or "",
        "article_count": int(row["article_count"] or len(sources)),
        "last_updated": row["last_updated"] or "",
        "image_url": _safe_image_url(row["image_url"]),
        "bullets": bullets,
        "disagreements": disagreements,
    }
    stored = set_cached_json(key, {"story": story_data, "sources": sources})
    return story_data, sources, ("MISS" if stored else "BYPASS")


def warm_feed_cache(max_pages: int = 5) -> int:
    """Pre-populate initial feed pages in Redis and return pages warmed."""
    warmed = 0
    with app.test_request_context():
        for page in range(max_pages):
            _, has_more, _, state = _load_story_page(PAGE_SIZE, page * PAGE_SIZE)
            if state == "BYPASS":
                break
            warmed += 1
            if not has_more:
                break
    return warmed


@app.route("/")
def index() -> Any:
    """Render the home page with the initial page of summarized stories."""
    stories, has_more, next_offset, cache_state = _load_story_page(PAGE_SIZE, 0)
    resp = make_response(
        render_template(
            "index.html",
            stories=stories,
            has_more=has_more,
            next_offset=next_offset,
            cache_state=cache_state,
        )
    )
    resp.headers["X-Cache"] = cache_state
    return resp


@app.route("/api/stories")
def api_stories() -> Any:
    """Return a JSON page of summarized stories for infinite scroll."""
    try:
        offset = max(0, int(request.args.get("offset", 0)))
    except ValueError:
        offset = 0
    try:
        limit = min(50, max(1, int(request.args.get("limit", PAGE_SIZE))))
    except ValueError:
        limit = PAGE_SIZE
    stories, has_more, next_offset, cache_state = _load_story_page(limit, offset)
    resp = make_response(
        jsonify(
            {
                "stories": stories,
                "has_more": has_more,
                "next_offset": next_offset,
                "cache": cache_state,
            }
        )
    )
    resp.headers["X-Cache"] = cache_state
    return resp


@app.route("/story/<int:story_id>")
def story_detail(story_id: int) -> Any:
    """Render the detail page for a single story or return 404."""
    loaded = _load_story_detail(story_id)
    if loaded is None:
        abort(404)
    story_data, sources, cache_state = loaded
    resp = make_response(render_template("story.html", story=story_data, sources=sources))
    resp.headers["X-Cache"] = cache_state
    return resp


@app.route("/health")
def health() -> Any:
    """Return service health status JSON including Redis connectivity."""
    return jsonify({"status": "ok", "redis": cache_status()})


if __name__ == "__main__":
    app.run(debug=True)
