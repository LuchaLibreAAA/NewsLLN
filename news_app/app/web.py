from datetime import datetime
import json
import os
from pathlib import Path
import threading
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, abort, jsonify, make_response, render_template, request, url_for

import app.config as config
from app.cache import (
    cache_status,
    feed_count_key,
    feed_page_key,
    get_cached_json,
    get_cached_text,
    get_feed_version,
    set_cached_json,
    set_cached_text,
    story_detail_key,
)
from app.db import (
    count_articles,
    count_summarized_stories,
    get_story,
    get_story_articles,
    init_db,
    list_categories,
    list_stories,
)

PAGE_SIZE = 8
AUTHOR_NAME = "Soumyashis Ghosh"
GITHUB_URL = "https://github.com/LuchaLibreAAA"
REPO_URL = "https://github.com/LuchaLibreAAA/NewsLLN"
DEFAULT_CATEGORIES = ["World", "India", "Tech", "Business", "Sports"]

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
app = Flask(__name__, template_folder=str(TEMPLATE_DIR))

_sync_started = False
_sync_lock = threading.Lock()
_sync_running = False


@app.before_request
def ensure_db_initialized() -> None:
    """Ensure SQLite tables exist before handling requests."""
    init_db()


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


def _get_total_stories(version: int, category: str = "", query: str = "") -> int:
    """Return total summarized story count, cached in Redis per feed version."""
    c_key = feed_count_key(version, category, query)
    cached = get_cached_text(c_key)
    if cached is not None:
        try:
            return max(0, int(cached))
        except ValueError:
            pass
    total = count_summarized_stories(category=category, query=query)
    set_cached_text(c_key, str(total))
    return total


def _load_story_page(
    limit: int,
    offset: int,
    category: str = "",
    query: str = "",
) -> tuple[list[dict[str, Any]], bool, int, str, int]:
    """Load one page of summarized stories from Redis cache with endless wrap-around."""
    version = get_feed_version()
    total = _get_total_stories(version, category, query)
    if total == 0:
        return [], False, 0, "BYPASS", 0

    effective_offset = offset % total if total > 1 else 0
    if total <= 1 and offset >= total:
        return [], False, offset, "BYPASS", total

    key = feed_page_key(version, limit, effective_offset, category, query)
    cached = get_cached_json(key)
    if isinstance(cached, dict) and isinstance(cached.get("stories"), list):
        stories = cached["stories"]
        has_more = total > 1
        next_offset = offset + len(stories)
        return stories, has_more, next_offset, "HIT", total

    rows = list_stories(limit, offset=effective_offset, category=category, query=query)
    if total > limit and len(rows) < limit:
        remaining = limit - len(rows)
        rows = list(rows) + list(list_stories(remaining, offset=0, category=category, query=query))

    cards = [card for row in rows if (card := _serialize_story_card(row)) is not None]
    has_more = total > 1
    next_offset = offset + len(cards)
    payload = {
        "stories": cards,
        "has_more": has_more,
        "next_offset": len(cards),
        "total": total,
    }
    stored = set_cached_json(key, payload)
    return cards, has_more, next_offset, ("MISS" if stored else "BYPASS"), total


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


def warm_feed_cache(max_pages: int = 8) -> int:
    """Pre-populate initial feed pages in Redis and return pages warmed."""
    warmed = 0
    with app.test_request_context():
        version = get_feed_version()
        total = _get_total_stories(version)
        if total == 0:
            return 0
        total_pages = min(max_pages, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        for page in range(total_pages):
            _, _, _, state, _ = _load_story_page(PAGE_SIZE, page * PAGE_SIZE)
            if state == "BYPASS":
                break
            warmed += 1
    return warmed


def _run_sync_job(article_limit: int | None = None) -> None:
    """Execute pipeline sync safely under a single-flight lock."""
    global _sync_running
    with _sync_lock:
        if _sync_running:
            return
        _sync_running = True
    try:
        from app.pipeline import run_pipeline

        run_pipeline(article_limit=article_limit)
    except Exception as exc:
        print(f"Background pipeline sync failed: {exc}")
    finally:
        with _sync_lock:
            _sync_running = False


def trigger_async_sync(article_limit: int | None = None) -> bool:
    """Launch a background sync thread if one is not already running."""
    with _sync_lock:
        if _sync_running:
            return False
    threading.Thread(target=_run_sync_job, args=(article_limit,), daemon=True).start()
    return True


def start_background_sync_if_enabled() -> None:
    """Start boot ingestion and 30-minute scheduler when ENABLE_BACKGROUND_SYNC=true."""
    global _sync_started
    if os.getenv("ENABLE_BACKGROUND_SYNC", "").lower() != "true":
        return
    with _sync_lock:
        if _sync_started:
            return
        _sync_started = True

    init_db()
    if count_summarized_stories() == 0:
        trigger_async_sync(article_limit=8)

    scheduler = BackgroundScheduler()
    scheduler.add_job(_run_sync_job, trigger="interval", minutes=30, max_instances=1)
    scheduler.start()


@app.route("/")
def index() -> Any:
    """Render the home page with interactive filters and initial story briefing feed."""
    category = request.args.get("category", "").strip()
    query = request.args.get("q", "").strip()
    stories, has_more, next_offset, cache_state, total_stories = _load_story_page(
        PAGE_SIZE,
        0,
        category=category,
        query=query,
    )
    db_categories = list_categories()
    categories = db_categories if db_categories else DEFAULT_CATEGORIES
    resp = make_response(
        render_template(
            "index.html",
            stories=stories,
            has_more=has_more,
            next_offset=next_offset,
            cache_state=cache_state,
            total_stories=total_stories,
            categories=categories,
            active_category=category,
            search_query=query,
            redis_status=cache_status(),
            is_syncing=_sync_running,
        )
    )
    resp.headers["X-Cache"] = cache_state
    return resp


@app.route("/about")
def about() -> str:
    """Render the creator and GitHub repository page."""
    return render_template(
        "about.html",
        author_name=AUTHOR_NAME,
        github_url=GITHUB_URL,
        repo_url=REPO_URL,
    )


@app.route("/api/stories")
def api_stories() -> Any:
    """Return a JSON page of summarized stories for infinite scroll and filtering."""
    category = request.args.get("category", "").strip()
    query = request.args.get("q", "").strip()
    try:
        offset = max(0, int(request.args.get("offset", 0)))
    except ValueError:
        offset = 0
    try:
        limit = min(50, max(1, int(request.args.get("limit", PAGE_SIZE))))
    except ValueError:
        limit = PAGE_SIZE
    stories, has_more, next_offset, cache_state, total = _load_story_page(
        limit,
        offset,
        category=category,
        query=query,
    )
    resp = make_response(
        jsonify(
            {
                "stories": stories,
                "has_more": has_more,
                "next_offset": next_offset,
                "cache": cache_state,
                "total": total,
            }
        )
    )
    resp.headers["X-Cache"] = cache_state
    return resp


@app.route("/api/status")
def api_status() -> Any:
    """Return live story/article counts, sync state, and Redis connectivity."""
    return jsonify(
        {
            "story_count": count_summarized_stories(),
            "article_count": count_articles(),
            "syncing": _sync_running,
            "redis": cache_status(),
        }
    )


@app.route("/api/sync", methods=["POST"])
def api_sync() -> Any:
    """Trigger a non-blocking background pipeline sync if Gemini key is configured."""
    if not config.GEMINI_API_KEY or config.GEMINI_API_KEY == "your_key_here":
        return jsonify({"started": False, "error": "GEMINI_API_KEY is not configured"}), 400
    started = trigger_async_sync(article_limit=10)
    status_code = 202 if started else 200
    return jsonify({"started": started, "syncing": True}), status_code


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


start_background_sync_if_enabled()

if __name__ == "__main__":
    app.run(debug=True)
