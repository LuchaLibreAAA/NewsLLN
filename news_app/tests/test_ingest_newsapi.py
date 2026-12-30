from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import app.cache as cache
import app.config as cfg
import app.db as db
import app.ingest as ingest
from tests.test_cache import FakeRedis


def test_ingest_all_newsapi_with_snippet_fallback_and_redis_cache(tmp_path: Path) -> None:
    """Verify NewsAPI ingestion, snippet fallback, urlToImage, and Redis caching."""
    orig_db = db.DB_PATH
    orig_key = cfg.NEWSAPI_KEY
    orig_topics = cfg.NEWSAPI_TOPICS
    orig_redis = cfg.REDIS_URL
    cache.reset_cache_state()
    fake_redis = FakeRedis()

    try:
        db_path = str(tmp_path / "newsapi_test.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        cfg.NEWSAPI_KEY = "test-newsapi-key"
        cfg.REDIS_URL = "redis://remote.example.com:6379/0"
        cfg.NEWSAPI_TOPICS = [
            {
                "name": "Tech",
                "category": "Tech",
                "endpoint": "top-headlines",
                "params": {"category": "technology", "language": "en", "pageSize": 5},
            }
        ]
        db.init_db()

        newsapi_payload = {
            "status": "ok",
            "articles": [
                {
                    "source": {"name": "Tech Wire"},
                    "title": "AI Chips Reach New Milestone",
                    "description": "Engineers announced a breakthrough chip architecture today.",
                    "content": "Engineers announced a breakthrough chip architecture today with 2x efficiency gains across data centers. [+1500 chars]",
                    "url": "https://example.com/ai-chips",
                    "urlToImage": "https://example.com/ai-chips.jpg",
                    "publishedAt": "2026-12-18T10:00:00Z",
                },
                {
                    "source": {"name": "Tech Wire"},
                    "title": "[Removed]",
                    "url": "https://removed.example.com",
                },
            ],
        }

        def fake_get(url: str, **_kwargs: object) -> MagicMock:
            resp = MagicMock()
            if "newsapi.org" in url:
                resp.status_code = 200
                resp.json.return_value = newsapi_payload
                return resp
            raise RuntimeError("Publisher blocks scraping")

        with (
            patch.object(cache.redis, "from_url", return_value=fake_redis),
            patch.object(ingest.requests, "get", side_effect=fake_get) as mock_get,
        ):
            saved = ingest.ingest_all()
            assert saved == 1

            # Second fetch for identical query hits Redis cache with no extra NewsAPI HTTP call
            cached_articles = ingest.fetch_newsapi(
                "top-headlines",
                {"category": "technology", "language": "en", "pageSize": 5},
            )
            assert len(cached_articles) == 2
            newsapi_calls = [c for c in mock_get.call_args_list if "newsapi.org" in c.args[0]]
            assert len(newsapi_calls) == 1

            conn = db.get_conn()
            row = conn.execute("SELECT title, body, image_url FROM articles").fetchone()
            conn.close()
            assert row["title"] == "AI Chips Reach New Milestone"
            assert "[+1500 chars]" not in row["body"]
            assert row["image_url"] == "https://example.com/ai-chips.jpg"
    finally:
        db.DB_PATH = orig_db
        cfg.DB_PATH = orig_db
        cfg.NEWSAPI_KEY = orig_key
        cfg.NEWSAPI_TOPICS = orig_topics
        cfg.REDIS_URL = orig_redis
        cache.reset_cache_state()


def test_search_newsapi_normalizes_articles() -> None:
    """Verify search_newsapi returns clean normalized dicts and skips removed entries."""
    orig_key = cfg.NEWSAPI_KEY
    orig_redis = cfg.REDIS_URL
    cache.reset_cache_state()
    try:
        cfg.NEWSAPI_KEY = "test-newsapi-key"
        cfg.REDIS_URL = ""
        fake_resp = SimpleNamespace(
            status_code=200,
            raise_for_status=lambda: None,
            json=lambda: {
                "status": "ok",
                "articles": [
                    {
                        "source": {"name": "Global Press"},
                        "title": "Clean Energy Grid Expands",
                        "description": "Solar capacity grew 30%.",
                        "url": "https://example.com/energy",
                        "urlToImage": "https://example.com/energy.jpg",
                        "publishedAt": "2026-12-18T12:00:00Z",
                    },
                    {"source": {"name": "X"}, "title": "[Removed]", "url": "https://example.com/rem"},
                ],
            },
        )
        with patch.object(ingest.requests, "get", return_value=fake_resp):
            results = ingest.search_newsapi("clean energy", limit=5)
            assert len(results) == 1
            assert results[0]["title"] == "Clean Energy Grid Expands"
            assert results[0]["source_name"] == "Global Press"
            assert results[0]["image_url"] == "https://example.com/energy.jpg"
    finally:
        cfg.NEWSAPI_KEY = orig_key
        cfg.REDIS_URL = orig_redis
        cache.reset_cache_state()


def test_extract_skips_non_html_content_type() -> None:
    """Verify binary/PDF Content-Type skips trafilatura and falls back to snippet."""
    fake_resp = MagicMock()
    fake_resp.headers = {"Content-Type": "application/pdf"}
    fake_resp.text = "%PDF-1.7 binary"
    fake_resp.raise_for_status.return_value = None

    item = {
        "description": "Report outlines renewable targets across regions with detailed investment projections.",
        "content": "Total clean power capacity doubled over the past three years. [+500 chars]",
        "urlToImage": "https://example.com/report.jpg",
    }
    with (
        patch.object(ingest.requests, "get", return_value=fake_resp),
        patch.object(ingest.trafilatura, "extract") as mock_extract,
    ):
        body, img = ingest._extract_article_body_and_image("https://example.com/report.pdf", item)
        mock_extract.assert_not_called()
        assert body is not None
        assert "renewable targets" in body
        assert img == "https://example.com/report.jpg"


def test_fetch_newsapi_non_dict_and_zero_limit_search_ingest() -> None:
    """Verify non-dict NewsAPI payloads raise RuntimeError and zero-limit ingest skips HTTP."""
    orig_key = cfg.NEWSAPI_KEY
    orig_redis = cfg.REDIS_URL
    cache.reset_cache_state()
    try:
        cfg.NEWSAPI_KEY = "test-newsapi-key"
        cfg.REDIS_URL = ""

        bad_resp = SimpleNamespace(
            status_code=200,
            raise_for_status=lambda: None,
            json=lambda: ["unexpected", "list"],
        )
        with patch.object(ingest.requests, "get", return_value=bad_resp):
            try:
                ingest.fetch_newsapi("top-headlines", {"language": "en"})
                raise AssertionError("Expected RuntimeError on non-dict NewsAPI payload")
            except RuntimeError as exc:
                assert "NewsAPI request failed" in str(exc)

        with patch.object(ingest.requests, "get", side_effect=AssertionError("HTTP must not run")):
            assert ingest.ingest_search_topic("ai", limit=0) == 0
            assert ingest.ingest_search_topic("   ", limit=5) == 0
            assert ingest.search_newsapi("   ", limit=5) == []

        non_dict_source_resp = SimpleNamespace(
            status_code=200,
            raise_for_status=lambda: None,
            json=lambda: {
                "status": "ok",
                "articles": [
                    {
                        "source": "Raw String Source",
                        "title": "Grid Update",
                        "description": "Battery storage rose.",
                        "url": "https://example.com/grid",
                    }
                ],
            },
        )
        with patch.object(ingest.requests, "get", return_value=non_dict_source_resp):
            items = ingest.search_newsapi("grid", limit=5)
            assert len(items) == 1
            assert items[0]["source_name"] == "NewsAPI"
    finally:
        cfg.NEWSAPI_KEY = orig_key
        cfg.REDIS_URL = orig_redis
        cache.reset_cache_state()
