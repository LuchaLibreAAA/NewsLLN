from datetime import datetime
import json
from pathlib import Path
from typing import Any

from flask import Flask, abort, jsonify, render_template, request, url_for

from app.db import get_story, get_story_articles, list_stories

PAGE_SIZE = 12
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


def _load_story_page(limit: int, offset: int) -> tuple[list[dict[str, Any]], bool, int]:
    """Load one page of summarized story cards plus pagination metadata."""
    rows = list_stories(limit + 1, offset=offset)
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    cards = [card for row in page_rows if (card := _serialize_story_card(row)) is not None]
    next_offset = offset + len(page_rows)
    return cards, has_more, next_offset


@app.route("/")
def index() -> str:
    """Render the home page with the initial page of summarized stories."""
    stories, has_more, next_offset = _load_story_page(PAGE_SIZE, 0)
    return render_template(
        "index.html",
        stories=stories,
        has_more=has_more,
        next_offset=next_offset,
    )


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
    stories, has_more, next_offset = _load_story_page(limit, offset)
    return jsonify(
        {
            "stories": stories,
            "has_more": has_more,
            "next_offset": next_offset,
        }
    )


@app.route("/story/<int:story_id>")
def story_detail(story_id: int) -> str:
    """Render the detail page for a single story or return 404."""
    row = get_story(story_id)
    if row is None or not row["summary_json"]:
        abort(404)

    try:
        summary = json.loads(row["summary_json"])
    except (TypeError, json.JSONDecodeError):
        abort(404)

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
    return render_template("story.html", story=story_data, sources=sources)


@app.route("/health")
def health() -> Any:
    """Return service health status JSON."""
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(debug=True)
