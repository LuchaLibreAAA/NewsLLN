from datetime import datetime
import html
import json
import os
from pathlib import Path
import threading
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, Response, abort, jsonify, make_response, redirect, render_template, request, url_for

import app.config as config
import app.db as db_mod
from app.cache import (
    bump_feed_version,
    cache_status,
    feed_count_key,
    feed_page_key,
    get_cached_json,
    get_cached_text,
    get_feed_version,
    search_cache_key,
    set_cached_json,
    set_cached_text,
    story_detail_key,
)
from app.chat import answer_question
from app.cluster import cluster_articles
from app.db import (
    count_articles,
    count_summarized_stories,
    get_story,
    get_story_articles,
    init_db,
    list_categories,
    list_stories,
)
from app.ingest import ingest_search_topic, search_newsapi
from app.summarize import summarize_articles, summarize_stories

PAGE_SIZE = 8
AUTHOR_NAME = "SG"
GITHUB_URL = "https://github.com/LuchaLibreAAA"
REPO_URL = "https://github.com/LuchaLibreAAA/NewsLLN"
DEFAULT_CATEGORIES = ["World", "India", "Tech", "Business", "Sports"]

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app = Flask(__name__, template_folder=str(TEMPLATE_DIR), static_folder=str(STATIC_DIR))

_sync_started = False
_sync_lock = threading.Lock()
_sync_running = False
_initialized_db_path: str = ""


@app.before_request
def ensure_db_initialized() -> None:
    """Ensure SQLite tables exist once per database path."""
    global _initialized_db_path
    current_path = db_mod.DB_PATH
    if _initialized_db_path != current_path or not os.path.exists(current_path):
        init_db()
        _initialized_db_path = current_path


@app.after_request
def add_security_headers(response: Response) -> Response:
    """Attach basic MIME-sniffing protection header to all responses."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return response


@app.context_processor
def inject_edition_date() -> dict[str, str]:
    """Provide the current edition date string to all templates."""
    return {"edition_date": datetime.now().strftime("%a, %d %b %Y")}


def _safe_image_url(url: str | None) -> str:
    """Return a trimmed http/https image URL without internal whitespace, or empty string."""
    if url and isinstance(url, str):
        cleaned = url.strip()
        if cleaned.startswith(("https://", "http://")) and not any(ch.isspace() for ch in cleaned):
            return cleaned
    return ""


def _fallback_image_url(category: str | None) -> str:
    """Return the local editorial SVG fallback URL for a story category."""
    slug = (category or "news").strip().lower()
    slug = "".join(ch for ch in slug if ch.isalnum() or ch == "-") or "news"
    return url_for("fallback_image", category=slug)


_CATEGORY_MOTIFS: dict[str, str] = {
    "world": '<circle cx="400" cy="195" r="54"/><ellipse cx="400" cy="195" rx="24" ry="54"/><line x1="346" y1="195" x2="454" y2="195"/><line x1="354" y1="168" x2="446" y2="168"/><line x1="354" y1="222" x2="446" y2="222"/>',
    "india": '<circle cx="400" cy="195" r="52"/><circle cx="400" cy="195" r="10" fill="#D9381E" stroke="none"/><line x1="400" y1="143" x2="400" y2="247"/><line x1="348" y1="195" x2="452" y2="195"/><line x1="363" y1="158" x2="437" y2="232"/><line x1="437" y1="158" x2="363" y2="232"/>',
    "tech": '<rect x="358" y="153" width="84" height="84" rx="6"/><rect x="380" y="175" width="40" height="40" rx="2" stroke="#D9381E"/><line x1="378" y1="138" x2="378" y2="153"/><line x1="422" y1="138" x2="422" y2="153"/><line x1="378" y1="237" x2="378" y2="252"/><line x1="422" y1="237" x2="422" y2="252"/><line x1="343" y1="175" x2="358" y2="175"/><line x1="343" y1="215" x2="358" y2="215"/><line x1="442" y1="175" x2="457" y2="175"/><line x1="442" y1="215" x2="457" y2="215"/>',
    "business": '<polyline points="346,232 378,200 404,216 452,162"/><polyline points="428,162 452,162 452,186" stroke="#D9381E"/><line x1="342" y1="244" x2="458" y2="244"/>',
    "sports": '<circle cx="400" cy="195" r="52"/><path d="M362 158 C388 184, 388 206, 362 232"/><path d="M438 158 C412 184, 412 206, 438 232"/><line x1="348" y1="195" x2="452" y2="195" stroke="#D9381E"/>',
}
_DEFAULT_MOTIF = '<rect x="352" y="152" width="96" height="86" rx="4"/><line x1="368" y1="174" x2="432" y2="174" stroke="#D9381E"/><line x1="368" y1="194" x2="432" y2="194"/><line x1="368" y1="212" x2="414" y2="212"/>'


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
        try:
            art_id_int = int(art_id)
        except (TypeError, ValueError):
            continue
        if art_id_int in article_id_to_num:
            aid_to_num[aid] = article_id_to_num[art_id_int]
    return sources, aid_to_num


def _serialize_story_card(row: Any) -> dict[str, Any] | None:
    """Serialize a story row into a card dictionary, or None on bad JSON."""
    try:
        summary = json.loads(row["summary_json"])
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(summary, dict):
        return None
    story_id = int(row["id"])
    fallback_url = _fallback_image_url(row["category"])
    return {
        "id": story_id,
        "url": url_for("story_detail", story_id=story_id),
        "headline": summary.get("headline") or row["title"] or "Untitled story",
        "tldr": summary.get("tldr", ""),
        "category": row["category"] or "",
        "article_count": int(row["article_count"] or 0),
        "last_updated": row["last_updated"] or "",
        "image_url": _safe_image_url(row["image_url"]) or fallback_url,
        "fallback_image_url": fallback_url,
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
    sort_mode: str = "photos",
) -> tuple[list[dict[str, Any]], bool, int, str, int]:
    """Load one page of summarized stories from Redis cache with endless wrap-around."""
    if limit <= 0:
        return [], False, 0, "BYPASS", 0
    version = get_feed_version()
    total = _get_total_stories(version, category, query)
    if total == 0:
        return [], False, 0, "BYPASS", 0

    effective_offset = offset % total if total > 1 else 0
    if total <= 1 and offset >= total:
        return [], False, offset, "BYPASS", total

    normalized_sort = "latest" if sort_mode == "latest" else "photos"
    key = feed_page_key(version, limit, effective_offset, category, query, normalized_sort)
    cached = get_cached_json(key)
    if isinstance(cached, dict) and isinstance(cached.get("stories"), list):
        stories = cached["stories"]
        has_more = total > 1
        next_offset = offset + len(stories)
        return stories, has_more, next_offset, "HIT", total

    photos_first = normalized_sort != "latest"
    rows = list_stories(
        limit,
        offset=effective_offset,
        category=category,
        query=query,
        photos_first=photos_first,
    )
    if total > limit and len(rows) < limit:
        remaining = limit - len(rows)
        rows = list(rows) + list(
            list_stories(
                remaining,
                offset=0,
                category=category,
                query=query,
                photos_first=photos_first,
            )
        )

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
        cached_sources = cached.get("sources")
        return cached["story"], cached_sources if isinstance(cached_sources, list) else [], "HIT"

    row = get_story(story_id)
    if row is None or not row["summary_json"]:
        return None

    try:
        summary = json.loads(row["summary_json"])
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(summary, dict):
        return None

    articles = get_story_articles(story_id)
    id_map = summary.get("id_map", {})
    if not isinstance(id_map, dict):
        id_map = {}
    sources, aid_to_num = _build_source_index(articles, id_map)

    raw_bullets = summary.get("bullets")
    bullets: list[dict[str, Any]] = []
    for item in raw_bullets if isinstance(raw_bullets, list) else []:
        if isinstance(item, dict):
            text = str(item.get("text", ""))
            raw_sources = item.get("sources")
            source_list = raw_sources if isinstance(raw_sources, list) else []
        else:
            text = str(item)
            source_list = []
        nums: list[int] = []
        for aid in source_list:
            if aid in aid_to_num:
                nums.append(aid_to_num[aid])
            elif isinstance(aid, str) and aid.startswith("a") and aid[1:].isdigit():
                idx = int(aid[1:])
                if 1 <= idx <= len(sources):
                    nums.append(idx)
        bullets.append({"text": text, "source_nums": nums})

    raw_disagreements = summary.get("disagreements")
    disagreements = (
        [str(d) for d in raw_disagreements if d]
        if isinstance(raw_disagreements, list)
        else []
    )
    fallback_url = _fallback_image_url(row["category"])
    story_data = {
        "id": int(row["id"]),
        "headline": summary.get("headline") or row["title"] or "Untitled story",
        "tldr": summary.get("tldr", ""),
        "category": row["category"] or "",
        "article_count": int(row["article_count"] or len(sources)),
        "last_updated": row["last_updated"] or "",
        "image_url": _safe_image_url(row["image_url"]) or fallback_url,
        "fallback_image_url": fallback_url,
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
    category = request.args.get("category", "").strip()[:50]
    query = request.args.get("q", "").strip()[:200]
    sort_mode = "latest" if request.args.get("sort", "").strip().lower() == "latest" else "photos"
    stories, has_more, next_offset, cache_state, total_stories = _load_story_page(
        PAGE_SIZE,
        0,
        category=category,
        query=query,
        sort_mode=sort_mode,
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
            active_sort=sort_mode,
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
    category = request.args.get("category", "").strip()[:50]
    query = request.args.get("q", "").strip()[:200]
    sort_mode = "latest" if request.args.get("sort", "").strip().lower() == "latest" else "photos"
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
        sort_mode=sort_mode,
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


@app.route("/api/search")
def api_search() -> Any:
    """Search local summarized briefings and live NewsAPI articles (Redis-cached)."""
    query = request.args.get("q", "").strip()[:200]
    category = request.args.get("category", "").strip()[:50]
    if not query:
        return jsonify({"error": "Search query 'q' is required"}), 400

    version = get_feed_version()
    cache_key = search_cache_key(f"v{version}:{category.lower()}:{query}")
    cached = get_cached_json(cache_key)
    if isinstance(cached, dict):
        resp = make_response(jsonify({**cached, "cache": "HIT"}))
        resp.headers["X-Cache"] = "HIT"
        return resp

    briefings, has_more, next_offset, _, total = _load_story_page(
        PAGE_SIZE,
        0,
        category=category,
        query=query,
    )
    live_articles: list[dict[str, Any]] = []
    if config.NEWSAPI_KEY:
        try:
            live_articles = search_newsapi(query, limit=6)
        except Exception as exc:
            print(f"Live NewsAPI search skipped: {exc}")

    payload = {
        "query": query,
        "briefings": briefings,
        "total_briefings": total,
        "has_more": has_more,
        "next_offset": next_offset,
        "live_articles": live_articles,
    }
    stored = set_cached_json(cache_key, payload, ttl=900)
    state = "MISS" if stored else "BYPASS"
    resp = make_response(jsonify({**payload, "cache": state}))
    resp.headers["X-Cache"] = state
    return resp


@app.route("/api/search/ingest", methods=["POST"])
def api_search_ingest() -> Any:
    """Fetch and summarize up to 5 NewsAPI articles for a searched topic."""
    global _sync_running
    raw = request.get_json(silent=True)
    data = raw if isinstance(raw, dict) else {}
    query = str(data.get("query", "")).strip()[:200]
    if not query:
        return jsonify({"error": "Search query is required"}), 400
    if not config.NEWSAPI_KEY:
        return jsonify({"error": "NEWSAPI_KEY is not configured"}), 400
    if not config.GEMINI_API_KEY or config.GEMINI_API_KEY == "your_key_here":
        return jsonify({"error": "GEMINI_API_KEY is not configured"}), 400

    with _sync_lock:
        if _sync_running:
            return jsonify({"error": "A sync is already in progress"}), 409
        _sync_running = True

    try:
        saved = ingest_search_topic(query, limit=5)
        summarized_articles = summarize_articles(limit=5)
        new_stories = cluster_articles()
        summarized_stories = summarize_stories()
        cache_version = bump_feed_version()
        warm_feed_cache()
        return jsonify(
            {
                "saved": saved,
                "summarized_articles": summarized_articles,
                "new_stories": new_stories,
                "summarized_stories": summarized_stories,
                "cache_version": cache_version,
            }
        )
    finally:
        with _sync_lock:
            _sync_running = False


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


@app.route("/api/chat", methods=["POST"])
def api_chat() -> Any:
    """Answer a user question grounded in summarized briefings."""
    raw = request.get_json(silent=True)
    data = raw if isinstance(raw, dict) else {}
    question = str(data.get("question", "")).strip()
    raw_story_id = data.get("story_id")
    story_id: int | None = None
    if raw_story_id is not None and str(raw_story_id).strip() != "":
        try:
            story_id = int(raw_story_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid story_id"}), 400
        if story_id <= 0:
            return jsonify({"error": "Invalid story_id"}), 400

    try:
        result = answer_question(question, story_id=story_id)
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        return jsonify({"error": f"Assistant unavailable: {exc}"}), 503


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


@app.route("/fallback-image/<category>.svg")
def fallback_image(category: str) -> Response:
    """Serve a lightweight editorial SVG fallback image for a story category."""
    key = category.strip().lower()
    label = html.escape((category.strip() or "News").upper()[:24])
    motif = _CATEGORY_MOTIFS.get(key, _DEFAULT_MOTIF)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450" role="img" aria-label="{label} briefing illustration">
  <rect width="800" height="450" fill="#EFECE6"/>
  <g stroke="#121212" stroke-opacity="0.07" stroke-width="1">
    <line x1="0" y1="90" x2="800" y2="90"/>
    <line x1="0" y1="360" x2="800" y2="360"/>
    <line x1="160" y1="0" x2="160" y2="450"/>
    <line x1="640" y1="0" x2="640" y2="450"/>
  </g>
  <rect x="44" y="38" width="12" height="12" fill="#D9381E"/>
  <text x="66" y="49" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="14" font-weight="600" letter-spacing="2" fill="#625F5A">WIRELINE</text>
  <g fill="none" stroke="#121212" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    {motif}
  </g>
  <text x="400" y="312" text-anchor="middle" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="16" font-weight="600" letter-spacing="3" fill="#625F5A">{label}</text>
</svg>"""
    resp = make_response(svg)
    resp.headers["Content-Type"] = "image/svg+xml; charset=utf-8"
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/favicon.ico")
def favicon() -> Any:
    """Redirect browser favicon requests to the Wireline logo asset."""
    return redirect(url_for("static", filename="images/wireline-logo.jpg"), code=302)


@app.errorhandler(404)
def handle_not_found(_err: Any) -> Any:
    """Render an editorial 404 page for HTML routes or JSON for API routes."""
    if request.path.startswith("/api/"):
        return jsonify({"error": "Not found"}), 404
    return render_template("404.html"), 404


@app.errorhandler(500)
def handle_server_error(_err: Any) -> Any:
    """Return a JSON 500 response for API routes or a concise message for HTML."""
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error"}), 500
    return "Internal server error", 500


@app.route("/health")
def health() -> Any:
    """Return service health status JSON including Redis connectivity."""
    return jsonify({"status": "ok", "redis": cache_status()})


start_background_sync_if_enabled()

if __name__ == "__main__":
    app.run(debug=True)
