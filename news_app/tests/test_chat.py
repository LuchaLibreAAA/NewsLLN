import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import app.cache as cache
import app.chat as chat
import app.config as cfg
import app.db as db
import app.llm as llm
import app.web as web


def test_chat_endpoint_and_story_grounding(tmp_path: Path) -> None:
    """Verify /api/chat validates input, grounds answers, and handles missing stories."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "chat_test.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()

        client = web.app.test_client()

        empty_resp = client.post("/api/chat", json={"question": "   "})
        assert empty_resp.status_code == 400

        no_stories = client.post("/api/chat", json={"question": "What happened today?"})
        assert no_stories.status_code == 200
        assert "No summarized briefings" in no_stories.get_json()["answer"]

        missing_story = client.post("/api/chat", json={"question": "Details?", "story_id": 999})
        assert missing_story.status_code == 404

        src_id = db.insert_source("BBC Tech", "https://example.com/tech.xml", "Tech")
        db.insert_article(src_id, "https://example.com/chip", "New AI Chip Unveiled", "Body", "2026-12-18")
        st_id = db.create_story("New AI Chip Unveiled", "Tech")
        db.assign_article_to_story(1, st_id)
        db.save_story_summary(
            st_id,
            json.dumps(
                {
                    "headline": "Startup unveils faster AI chip",
                    "tldr": "A new AI chip promises 2x efficiency.",
                    "bullets": [{"text": "Chip launches in Q2.", "sources": ["a1"]}],
                    "disagreements": [],
                    "id_map": {"a1": 1},
                }
            ),
            "Startup unveils faster AI chip",
        )

        with patch.object(chat, "ask_llm", return_value="The startup unveiled a faster AI chip launching in Q2.") as mock_llm:
            general = client.post("/api/chat", json={"question": "What is the top tech chip news?"})
            assert general.status_code == 200
            g_json = general.get_json()
            assert "faster AI chip" in g_json["answer"]
            assert g_json["sources"][0]["id"] == st_id

            scoped = client.post("/api/chat", json={"question": "When does it launch?", "story_id": st_id})
            assert scoped.status_code == 200
            assert mock_llm.call_count == 2
            prompt_sent = mock_llm.call_args[0][1]
            assert "BBC Tech: New AI Chip Unveiled" in prompt_sent
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_chat_uses_dedicated_backup_key_only(tmp_path: Path) -> None:
    """Verify chat uses GEMINI_CHAT_API_KEY while default ask_llm uses GEMINI_API_KEY."""
    orig_db = db.DB_PATH
    orig_key = cfg.GEMINI_API_KEY
    orig_chat_key = cfg.GEMINI_CHAT_API_KEY
    orig_redis = cfg.REDIS_URL
    cache.reset_cache_state()

    try:
        db_path = str(tmp_path / "key_iso.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        cfg.REDIS_URL = ""
        cfg.GEMINI_API_KEY = "primary-summarize-key"
        cfg.GEMINI_CHAT_API_KEY = "dedicated-chat-key"
        db.init_db()

        src_id = db.insert_source("BBC World", "https://example.com/w.xml", "World")
        db.insert_article(src_id, "https://example.com/w1", "Global Summit", "Body", "2026-12-18")
        st_id = db.create_story("Global Summit", "World")
        db.assign_article_to_story(1, st_id)
        db.save_story_summary(
            st_id,
            json.dumps({"headline": "Global Summit Opens", "tldr": "Leaders met.", "bullets": []}),
            "Global Summit Opens",
        )

        fake_client = MagicMock()
        fake_client.models.generate_content.return_value = SimpleNamespace(text="ok")
        with patch.object(llm.genai, "Client", return_value=fake_client) as mock_cls:
            chat.answer_question("What opened?", story_id=st_id)
            assert mock_cls.call_args_list[0].kwargs["api_key"] == "dedicated-chat-key"

            llm.ask_llm("sys", "summarize article")
            assert mock_cls.call_args_list[1].kwargs["api_key"] == "primary-summarize-key"
    finally:
        db.DB_PATH = orig_db
        cfg.DB_PATH = orig_db
        cfg.GEMINI_API_KEY = orig_key
        cfg.GEMINI_CHAT_API_KEY = orig_chat_key
        cfg.REDIS_URL = orig_redis
        cache.reset_cache_state()


def test_chat_skips_malformed_story_json(tmp_path: Path) -> None:
    """Verify _select_relevant_stories ignores malformed summary_json rows."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "chat_bad_json.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()

        sid = db.insert_source("Wire", "newsapi://wire", "Tech")
        db.insert_article(sid, "https://example.com/1", "Bad", "Body", "2026-12-21")
        st_bad = db.create_story("Bad", "Tech")
        db.assign_article_to_story(1, st_bad)
        db.save_story_summary(st_bad, "{broken-json", "Bad")

        db.insert_article(sid, "https://example.com/2", "Good", "Body", "2026-12-21")
        st_good = db.create_story("Good", "Tech")
        db.assign_article_to_story(2, st_good)
        db.save_story_summary(
            st_good,
            json.dumps({"headline": "Quantum chips advance", "tldr": "New milestone.", "bullets": []}),
            "Quantum chips advance",
        )

        selected = chat._select_relevant_stories("quantum chips")
        assert [int(r["id"]) for r in selected] == [st_good]
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_chat_rejects_non_dict_summary_and_empty_context(tmp_path: Path) -> None:
    """Verify non-dict summary_json raises LookupError when scoped and falls back when general."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "chat_non_dict.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()

        sid = db.insert_source("Wire", "newsapi://wire", "Tech")
        db.insert_article(sid, "https://example.com/1", "Array summary", "Body", "2026-12-21")
        st_id = db.create_story("Array summary", "Tech")
        db.assign_article_to_story(1, st_id)
        db.save_story_summary(st_id, json.dumps(["not", "an", "object"]), "Array summary")

        with patch.object(chat, "ask_llm", side_effect=AssertionError("LLM must not be called")):
            general = chat.answer_question("What happened?")
            assert "No summarized briefings" in general["answer"]
            assert general["sources"] == []

        try:
            chat.answer_question("Details?", story_id=st_id)
            raise AssertionError("Expected LookupError for non-dict story summary")
        except LookupError:
            pass

        block, ref = chat._format_story_context(
            {
                "id": st_id,
                "category": "Tech",
                "title": "Fallback",
                "summary_json": json.dumps({"headline": "H", "bullets": "bad", "disagreements": None}),
            }
        )
        assert "Story #" in block
        assert ref["title"] == "H"
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig
