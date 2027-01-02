import json
from pathlib import Path

import app.config as cfg
import app.db as db


def _use_temp_db(tmp_path: Path) -> str:
    """Point db module to an isolated temporary SQLite file and initialize it."""
    path = str(tmp_path / "test_news.db")
    db.DB_PATH = path
    cfg.DB_PATH = path
    db.init_db()
    return path


def test_insert_source_and_article_dedup(tmp_path: Path) -> None:
    """Verify source reuse and article URL deduplication."""
    orig = db.DB_PATH
    try:
        _use_temp_db(tmp_path)
        sid1 = db.insert_source("BBC World", "https://example.com/bbc.xml", "World")
        sid2 = db.insert_source("BBC World", "https://example.com/bbc.xml", "World")
        assert sid1 == sid2

        inserted = db.insert_article(
            sid1,
            "https://example.com/a1",
            "Title 1",
            "Body text",
            "2026-12-17",
            "https://example.com/img.jpg",
        )
        duplicate = db.insert_article(
            sid1,
            "https://example.com/a1",
            "Title 1",
            "Body text",
            "2026-12-17",
        )
        assert inserted is True
        assert duplicate is False
        assert db.article_exists("https://example.com/a1") is True
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_story_lifecycle_and_pagination(tmp_path: Path) -> None:
    """Verify story assignment, summary saving, image lookup, and offset pagination."""
    orig = db.DB_PATH
    try:
        _use_temp_db(tmp_path)
        sid = db.insert_source("The Hindu", "https://example.com/hindu.xml", "India")
        story_ids: list[int] = []
        for i in range(3):
            url = f"https://example.com/art-{i}"
            db.insert_article(sid, url, f"Story {i}", "Body", "2026-12-17", f"https://example.com/{i}.jpg")
            st_id = db.create_story(f"Story {i}", "India")
            art_id = db.get_articles_without_story()[0]["id"]
            db.assign_article_to_story(int(art_id), st_id)
            db.save_story_summary(st_id, json.dumps({"headline": f"H{i}", "tldr": f"T{i}", "bullets": []}), f"H{i}")
            story_ids.append(st_id)

        assert len(db.get_stories_needing_summary()) == 0
        page1 = db.list_stories(2, offset=0)
        page2 = db.list_stories(2, offset=2)
        assert len(page1) == 2
        assert len(page2) == 1
        assert page1[0]["image_url"] is not None
        assert db.get_story(story_ids[0]) is not None
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_list_stories_prioritizes_images_first(tmp_path: Path) -> None:
    """Verify stories with real images come before stories without images by default."""
    orig = db.DB_PATH
    try:
        _use_temp_db(tmp_path)
        sid = db.insert_source("BBC World", "https://example.com/bbc.xml", "World")

        # Older story WITH image
        db.insert_article(sid, "https://example.com/with-img", "With Image", "Body", "2026-12-17", "https://example.com/photo.jpg")
        st_with = db.create_story("With Image", "World")
        db.assign_article_to_story(1, st_with)
        db.save_story_summary(st_with, json.dumps({"headline": "With Image", "tldr": "T", "bullets": []}), "With Image")

        # Newer story WITHOUT image (higher id)
        db.insert_article(sid, "https://example.com/no-img", "No Image", "Body", "2026-12-18", None)
        st_without = db.create_story("No Image", "World")
        db.assign_article_to_story(2, st_without)
        db.save_story_summary(st_without, json.dumps({"headline": "No Image", "tldr": "T", "bullets": []}), "No Image")

        photos_first = db.list_stories(10, photos_first=True)
        assert [r["title"] for r in photos_first] == ["With Image", "No Image"]

        chronological = db.list_stories(10, photos_first=False)
        assert [r["title"] for r in chronological] == ["No Image", "With Image"]
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_story_image_subquery_ignores_non_http_urls(tmp_path: Path) -> None:
    """Verify invalid image strings on earlier articles do not mask later http(s) photos."""
    orig = db.DB_PATH
    try:
        _use_temp_db(tmp_path)
        sid = db.insert_source("Wire", "newsapi://wire", "World")
        db.insert_article(sid, "https://example.com/a1", "First", "Body", "2026-12-21", "javascript:alert(1)")
        db.insert_article(sid, "https://example.com/a2", "Second", "Body", "2026-12-21", "https://example.com/ok.jpg")
        st_id = db.create_story("First", "World")
        db.assign_article_to_story(1, st_id)
        db.assign_article_to_story(2, st_id)
        db.save_story_summary(st_id, json.dumps({"headline": "H", "tldr": "T", "bullets": []}), "H")

        listed = db.list_stories(5)
        assert listed[0]["image_url"] == "https://example.com/ok.jpg"
        assert db.get_story(st_id)["image_url"] == "https://example.com/ok.jpg"
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_db_clamps_negative_bounds_and_filters_by_source_or_category(tmp_path: Path) -> None:
    """Verify negative limit/offset/hours clamp safely and category/query filters work."""
    orig = db.DB_PATH
    try:
        _use_temp_db(tmp_path)
        sid_reuters = db.insert_source("Reuters Wire", "newsapi://reuters", "Business")
        sid_bbc = db.insert_source("BBC Tech", "newsapi://bbc-tech", "Tech")

        db.insert_article(sid_reuters, "https://example.com/r1", "Markets Rally", "Body", "2026-12-27")
        db.insert_article(sid_bbc, "https://example.com/b1", "Chip Launch", "Body", "2026-12-27")
        st1 = db.create_story("Markets Rally", "Business")
        st2 = db.create_story("Chip Launch", "Tech")
        db.assign_article_to_story(1, st1)
        db.assign_article_to_story(2, st2)
        db.save_story_summary(st1, json.dumps({"headline": "Markets", "tldr": "Stocks up."}), "Markets")
        db.save_story_summary(st2, json.dumps({"headline": "Chips", "tldr": "Fast CPU."}), "Chips")

        assert db.get_articles_without_summary(-1) == []
        assert db.list_stories(-5) == []
        assert len(db.list_stories(10, offset=-3)) == 2

        conn = db.get_conn()
        with conn:
            conn.execute("UPDATE articles SET created_at = datetime('now', '-1 hour')")
        conn.close()
        assert db.get_recent_story_articles(-4) == []
        assert len(db.get_recent_story_articles(2)) == 2

        assert db.list_categories() == ["Business", "Tech"]
        assert db.count_summarized_stories(category="business") == 1
        assert db.count_summarized_stories(query="reuters") == 1
        assert [r["title"] for r in db.list_stories(10, query="reuters")] == ["Markets"]

        conn = db.get_conn()
        indexes = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        conn.close()
        assert {"idx_articles_story_id", "idx_stories_category", "idx_stories_last_updated"} <= indexes
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig
