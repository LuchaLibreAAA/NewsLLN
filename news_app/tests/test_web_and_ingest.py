import json
from pathlib import Path
from unittest.mock import patch

import app.config as cfg
import app.db as db
import app.web as web
from app.ingest import extract_image_url


def test_extract_image_url_priority_and_safety() -> None:
    """Verify urlToImage priority, og:image fallback, and non-HTTP/whitespace rejection."""
    html = '<html><head><meta property="og:image" content="https://example.com/og.jpg"></head></html>'
    assert extract_image_url(html, {"urlToImage": "https://example.com/api.jpg"}) == "https://example.com/api.jpg"
    assert extract_image_url(html, {}) == "https://example.com/og.jpg"
    assert extract_image_url("<html></html>", {"urlToImage": "javascript:alert(1)"}) is None
    assert extract_image_url("<html></html>", {"urlToImage": "https://example.com/bad url.jpg"}) is None


def test_health_and_story_routes(tmp_path: Path) -> None:
    """Verify /health, /, /api/stories, /story/<id>, and 404 handling."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "web_test.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()

        client = web.app.test_client()
        health = client.get("/health")
        assert health.status_code == 200
        health_json = health.get_json()
        assert health_json["status"] == "ok"
        assert "redis" in health_json

        home_html = client.get("/").get_data(as_text=True)
        assert "No summarized stories yet" in home_html
        assert "About Us" in home_html
        assert "https://github.com/LuchaLibreAAA" in home_html
        assert "wireline-logo.jpg" in home_html
        assert "theme-toggle" in home_html

        logo_resp = client.get("/static/images/wireline-logo.jpg")
        assert logo_resp.status_code == 200
        logo_resp.close()

        about_resp = client.get("/about")
        assert about_resp.status_code == 200
        about_html = about_resp.get_data(as_text=True)
        assert "SG" in about_html
        assert "Soumyashis" not in about_html
        assert "https://github.com/LuchaLibreAAA/NewsLLN" in about_html

        svg_resp = client.get("/fallback-image/tech.svg")
        assert svg_resp.status_code == 200
        assert "image/svg+xml" in svg_resp.headers["Content-Type"]
        assert "TECH" in svg_resp.get_data(as_text=True)

        not_found = client.get("/story/999")
        assert not_found.status_code == 404
        assert "We could not find that briefing" in not_found.get_data(as_text=True)

        api_404 = client.get("/api/does-not-exist")
        assert api_404.status_code == 404
        assert api_404.get_json() == {"error": "Not found"}

        fav = client.get("/favicon.ico")
        assert fav.status_code == 302
        assert "wireline-logo.jpg" in fav.headers["Location"]

        src_id = db.insert_source("BBC World", "https://example.com/bbc.xml", "World")
        db.insert_article(src_id, "https://example.com/1", "Title", "Body", "2026-12-17", "https://example.com/p.jpg")
        db.insert_article(src_id, "https://example.com/2", "No Image Story", "Body", "2026-12-17", None)
        st_id = db.create_story("Title", "World")
        db.assign_article_to_story(1, st_id)
        db.save_story_summary(
            st_id,
            json.dumps(
                {
                    "headline": "Headline <script>x</script>",
                    "tldr": "Briefing text.",
                    "bullets": [{"text": "Key point.", "sources": ["a1"]}],
                    "disagreements": ["One outlet noted X."],
                    "id_map": {"a1": 1},
                }
            ),
            "Headline",
        )
        st2_id = db.create_story("No Image Story", "Tech")
        db.assign_article_to_story(2, st2_id)
        db.save_story_summary(
            st2_id,
            json.dumps({"headline": "Fallback Test", "tldr": "Briefing.", "bullets": []}),
            "Fallback Test",
        )

        api = client.get("/api/stories?offset=0&limit=5").get_json()
        assert len(api["stories"]) == 2
        assert api["has_more"] is True
        # Story with real image appears before story with fallback SVG by default
        assert api["stories"][0]["image_url"] == "https://example.com/p.jpg"
        assert api["stories"][1]["image_url"] == "/fallback-image/tech.svg"

        latest = client.get("/api/stories?offset=0&limit=5&sort=latest").get_json()
        assert latest["stories"][0]["headline"] == "Fallback Test"

        cat_match = client.get("/api/stories?category=World").get_json()
        assert len(cat_match["stories"]) == 1
        cat_miss = client.get("/api/stories?category=Sports").get_json()
        assert len(cat_miss["stories"]) == 0
        q_match = client.get("/api/stories?q=Briefing").get_json()
        assert len(q_match["stories"]) == 2

        st = client.get("/api/status").get_json()
        assert st["story_count"] == 2
        assert st["article_count"] == 2

        assert client.get("/api/search?q=").status_code == 400
        orig_newsapi = cfg.NEWSAPI_KEY
        try:
            cfg.NEWSAPI_KEY = "test-newsapi-key"
            with patch.object(
                web,
                "search_newsapi",
                return_value=[
                    {
                        "title": "Live Match Result",
                        "description": "Summary.",
                        "url": "https://example.com/live",
                        "source_name": "Live News",
                        "image_url": "",
                        "published_at": "2026-12-18",
                    }
                ],
            ):
                s_resp = client.get("/api/search?q=Briefing")
                assert s_resp.status_code == 200
                s_json = s_resp.get_json()
                assert len(s_json["briefings"]) == 2
                assert len(s_json["live_articles"]) == 1

            orig_gemini = cfg.GEMINI_API_KEY
            orig_running = web._sync_running
            try:
                cfg.GEMINI_API_KEY = "test-gemini-key"
                web._sync_running = True
                conflict = client.post("/api/search/ingest", json={"query": "tech"})
                assert conflict.status_code == 409
            finally:
                cfg.GEMINI_API_KEY = orig_gemini
                web._sync_running = orig_running
        finally:
            cfg.NEWSAPI_KEY = orig_newsapi

        detail = client.get(f"/story/{st_id}").get_data(as_text=True)
        assert "Where reports differ" in detail
        assert "&lt;script&gt;x&lt;/script&gt;" in detail
        assert "<script>x</script>" not in detail
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_security_header_about_copy_and_input_guards(tmp_path: Path) -> None:
    """Verify nosniff header, NewsAPI About copy, bad id_map handling, and chat story_id bounds."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "web_guards.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()

        client = web.app.test_client()
        health = client.get("/health")
        assert health.headers.get("X-Content-Type-Options") == "nosniff"

        about_html = client.get("/about").get_data(as_text=True)
        assert "NewsAPI v2" in about_html
        assert "RSS reporting" not in about_html

        bad_chat = client.post("/api/chat", json={"question": "Any news?", "story_id": -1})
        assert bad_chat.status_code == 400

        assert web._safe_image_url("  https://example.com/a.jpg  ") == "https://example.com/a.jpg"
        sources, aid_map = web._build_source_index(
            [{"id": 1, "source_name": "Wire", "title": "T", "url": "https://example.com/1"}],
            {"a1": "not-an-int", "a2": 1},
        )
        assert len(sources) == 1
        assert aid_map == {"a2": 1}

        long_q = "a" * 300
        with patch.object(web, "search_newsapi", return_value=[]) as mock_search:
            orig_key = cfg.NEWSAPI_KEY
            try:
                cfg.NEWSAPI_KEY = "test-key"
                resp = client.get(f"/api/search?q={long_q}")
                assert resp.status_code == 200
                assert len(resp.get_json()["query"]) == 200
                assert len(mock_search.call_args.args[0]) == 200
            finally:
                cfg.NEWSAPI_KEY = orig_key
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_template_accessibility_and_newsapi_copy(tmp_path: Path) -> None:
    """Verify NewsAPI syncing copy and aria/keyboard hooks across templates."""
    orig_db = db.DB_PATH
    orig_sync = web._sync_running
    try:
        db_path = str(tmp_path / "ui_a11y.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()

        client = web.app.test_client()
        web._sync_running = True
        home_html = client.get("/").get_data(as_text=True)
        assert "Fetching NewsAPI headlines" in home_html
        assert "Fetching RSS feeds" not in home_html
        assert 'id="sort-btn"' in home_html
        assert 'aria-pressed="true"' in home_html
        assert 'aria-label="Ask about the news"' in home_html
        assert 'ev.key === "Escape"' in home_html
        assert "hasRedis" in home_html

        sid = db.insert_source("Wire", "newsapi://wire", "World")
        db.insert_article(sid, "https://example.com/s", "Story", "Body", "2026-12-23")
        st_id = db.create_story("Story", "World")
        db.assign_article_to_story(1, st_id)
        db.save_story_summary(
            st_id,
            json.dumps({"headline": "A11y Story", "tldr": "Summary.", "bullets": []}),
            "A11y Story",
        )
        story_html = client.get(f"/story/{st_id}").get_data(as_text=True)
        assert 'role="group" aria-label="Briefing detail mode"' in story_html
        assert 'id="mode-full"' in story_html
        assert 'aria-pressed="true"' in story_html
        assert 'aria-pressed="false"' in story_html
        assert "Copy failed" in story_html
    finally:
        web._sync_running = orig_sync
        db.DB_PATH = orig_db
        cfg.DB_PATH = orig_db


def test_safe_image_url_whitespace_and_serialize_story_card_guards(tmp_path: Path) -> None:
    """Verify _safe_image_url rejects internal whitespace and _serialize_story_card rejects bad JSON."""
    assert web._safe_image_url("https://example.com/bad url.jpg") == ""
    assert web._safe_image_url("javascript:alert(1)") == ""

    orig_db = db.DB_PATH
    try:
        db_path = str(tmp_path / "serialize_guards.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()
        with web.app.test_request_context():
            assert web._fallback_image_url("Tech & AI!") == "/fallback-image/techai.svg"
            assert web._fallback_image_url("") == "/fallback-image/news.svg"
            assert web._serialize_story_card({"id": 1, "summary_json": "{bad"}) is None
            assert web._serialize_story_card({"id": 1, "summary_json": "[1, 2]"}) is None

        client = web.app.test_client()
        assert client.post("/api/chat", json=["not", "a", "dict"]).status_code == 400
        assert client.post("/api/search/ingest", json="bad-body").status_code == 400

        sid = db.insert_source("Wire", "newsapi://wire", "World")
        db.insert_article(sid, "https://example.com/bad-fields", "Bad Fields", "Body", "2026-12-30")
        st_id = db.create_story("Bad Fields", "World")
        db.assign_article_to_story(1, st_id)
        db.save_story_summary(
            st_id,
            json.dumps({"headline": "Bad Fields", "tldr": "T", "bullets": "oops", "disagreements": 123}),
            "Bad Fields",
        )
        assert client.get(f"/story/{st_id}").status_code == 200
        db.save_story_summary(st_id, json.dumps(["array"]), "Bad Fields")
        assert client.get(f"/story/{st_id}").status_code == 404

        assert web._load_story_page(0, 0) == ([], False, 0, "BYPASS", 0)
        with patch.object(web, "get_cached_json", return_value={"story": {"id": 1}, "sources": "invalid"}):
            story_data, sources, state = web._load_story_detail(1)
            assert state == "HIT"
            assert story_data == {"id": 1}
            assert sources == []
    finally:
        db.DB_PATH = orig_db
        cfg.DB_PATH = orig_db
