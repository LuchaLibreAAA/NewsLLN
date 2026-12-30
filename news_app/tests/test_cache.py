import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import app.cache as cache
import app.config as config
import app.db as db
import app.llm as llm
import app.web as web


class FakeRedis:
    """In-memory Redis double implementing the subset used by app.cache."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def ping(self) -> bool:
        """Simulate a healthy Redis PING."""
        return True

    def get(self, key: str) -> str | None:
        """Return stored string or None."""
        return self.store.get(key)

    def set(self, key: str, value: str) -> bool:
        """Store a string without expiry."""
        self.store[key] = value
        return True

    def setex(self, key: str, _ttl: int, value: str) -> bool:
        """Store a string with TTL ignored in memory."""
        self.store[key] = value
        return True

    def incr(self, key: str) -> int:
        """Increment and return an integer counter."""
        nxt = int(self.store.get(key, "0")) + 1
        self.store[key] = str(nxt)
        return nxt


def test_cache_status_and_version_bump() -> None:
    """Verify cache status reporting and versioned key invalidation."""
    orig_url = config.REDIS_URL
    cache.reset_cache_state()
    try:
        config.REDIS_URL = ""
        assert cache.cache_status() == "unconfigured"

        fake = FakeRedis()
        config.REDIS_URL = "redis://remote-cache.example.com:6379/0"
        with patch.object(cache.redis, "from_url", return_value=fake):
            assert cache.cache_status() == "connected"
            v1 = cache.get_feed_version()
            v2 = cache.bump_feed_version()
            assert v2 == v1 + 1
            assert cache.feed_page_key(v1, 8, 0) != cache.feed_page_key(v2, 8, 0)
            assert cache.feed_page_key(v1, -5, -10) == cache.feed_page_key(v1, 0, 0)
            fake.store[cache.FEED_VERSION_KEY] = "-3"
            assert cache.get_feed_version() == 0
    finally:
        config.REDIS_URL = orig_url
        cache.reset_cache_state()


def test_ask_llm_uses_redis_cache_to_skip_api() -> None:
    """Verify ask_llm serves cached replies from Redis without re-calling Gemini."""
    orig_url = config.REDIS_URL
    orig_key = config.GEMINI_API_KEY
    cache.reset_cache_state()
    fake = FakeRedis()
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = SimpleNamespace(text="cached hello")

    try:
        config.REDIS_URL = "redis://remote-cache.example.com:6379/0"
        config.GEMINI_API_KEY = "test-key"
        with (
            patch.object(cache.redis, "from_url", return_value=fake),
            patch.object(llm.genai, "Client", return_value=fake_client) as mock_cls,
        ):
            first = llm.ask_llm("sys", "user prompt")
            second = llm.ask_llm("sys", "user prompt")
            assert first == "cached hello"
            assert second == "cached hello"
            mock_cls.assert_called_once()
    finally:
        config.REDIS_URL = orig_url
        config.GEMINI_API_KEY = orig_key
        cache.reset_cache_state()


def test_web_infinite_scroll_and_detail_served_from_redis(tmp_path: Path) -> None:
    """Verify /api/stories and /story/<id> cache in Redis and avoid repeat DB reads."""
    orig_db = db.DB_PATH
    orig_url = config.REDIS_URL
    cache.reset_cache_state()
    fake = FakeRedis()

    try:
        db_path = str(tmp_path / "redis_web.db")
        db.DB_PATH = db_path
        config.DB_PATH = db_path
        db.init_db()

        src_id = db.insert_source("BBC World", "https://example.com/bbc.xml", "World")
        for i in range(10):
            db.insert_article(src_id, f"https://example.com/{i}", f"Title {i}", "Body", "2026-12-18")
            st_id = db.create_story(f"Title {i}", "World")
            db.assign_article_to_story(i + 1, st_id)
            db.save_story_summary(
                st_id,
                json.dumps(
                    {
                        "headline": f"Headline {i}",
                        "tldr": f"Briefing {i}",
                        "bullets": [{"text": "Point.", "sources": ["a1"]}],
                        "disagreements": [],
                        "id_map": {"a1": i + 1},
                    }
                ),
                f"Headline {i}",
            )

        config.REDIS_URL = "redis://remote-cache.example.com:6379/0"
        with patch.object(cache.redis, "from_url", return_value=fake):
            client = web.app.test_client()

            r1 = client.get("/api/stories?offset=0&limit=8")
            assert r1.status_code == 200
            assert r1.headers["X-Cache"] == "MISS"
            assert r1.get_json()["has_more"] is True

            with patch.object(web, "list_stories", side_effect=AssertionError("DB hit on cached page")):
                r2 = client.get("/api/stories?offset=0&limit=8")
                assert r2.status_code == 200
                assert r2.headers["X-Cache"] == "HIT"
                assert len(r2.get_json()["stories"]) == 8

            # Scroll past total (10): page at offset=8 returns 8 items (2 remaining + 6 wrapped) and keeps has_more=True
            r3 = client.get("/api/stories?offset=8&limit=8")
            assert r3.status_code == 200
            j3 = r3.get_json()
            assert len(j3["stories"]) == 8
            assert j3["has_more"] is True
            assert j3["next_offset"] == 16

            # Next wrapped cycle (offset=16 -> effective_offset=6) also stays continuous
            r4 = client.get("/api/stories?offset=16&limit=8")
            assert r4.status_code == 200
            assert len(r4.get_json()["stories"]) == 8
            assert r4.get_json()["has_more"] is True

            d1 = client.get("/story/1")
            assert d1.status_code == 200
            assert d1.headers["X-Cache"] == "MISS"

            with patch.object(web, "get_story", side_effect=AssertionError("DB hit on cached detail")):
                d2 = client.get("/story/1")
                assert d2.status_code == 200
                assert d2.headers["X-Cache"] == "HIT"

            warmed = web.warm_feed_cache(max_pages=3)
            assert warmed == 2
    finally:
        db.DB_PATH = orig_db
        config.DB_PATH = orig_db
        config.REDIS_URL = orig_url
        cache.reset_cache_state()


def test_cache_error_backoff_ttl_zero_and_negative_versions() -> None:
    """Verify Redis error cooldown, ttl=0 storage, invalid JSON decode, and version clamping."""
    orig_url = config.REDIS_URL
    cache.reset_cache_state()

    try:
        assert cache.feed_page_key(-4, 8, 0) == cache.feed_page_key(0, 8, 0)
        assert cache.feed_count_key(-4, "Tech", "ai") == cache.feed_count_key(0, "Tech", "ai")
        assert cache.story_detail_key(-2, 7) == "wireline:story:v0:7"

        config.REDIS_URL = "redis://down.example.com:6379/0"
        with patch.object(cache.redis, "from_url", side_effect=cache.RedisError("down")) as mock_from_url:
            assert cache.cache_status() == "unavailable"
            # Subsequent call within cooldown must not re-attempt redis.from_url
            assert cache.get_redis_client() is None
            mock_from_url.assert_called_once()

        cache.reset_cache_state()
        fake = FakeRedis()
        fake.store["bad-json"] = "{not-valid"
        with patch.object(cache.redis, "from_url", return_value=fake):
            assert cache.get_cached_json("bad-json") is None
            assert cache.set_cached_json("zero-ttl", {"ok": True}, ttl=0) is True
            assert cache.get_cached_json("zero-ttl") == {"ok": True}
            assert cache.set_cached_text("raw-zero", "hello", ttl=0) is True
            assert cache.get_cached_text("raw-zero") == "hello"

        with patch.object(fake, "setex", side_effect=cache.RedisError("write failed")):
            assert cache.set_cached_json("fail-write", {"a": 1}, ttl=60) is False
            assert cache.get_redis_client() is None

        cache.reset_cache_state()
        corrupt = FakeRedis()
        corrupt.store[cache.FEED_VERSION_KEY] = "not-a-number"
        with patch.object(cache.redis, "from_url", return_value=corrupt):
            assert cache.bump_feed_version() == 1
            assert cache.get_redis_client() is None
    finally:
        config.REDIS_URL = orig_url
        cache.reset_cache_state()
