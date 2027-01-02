import json
from pathlib import Path
from unittest.mock import patch

import app.config as cfg
import app.db as db
import app.summarize as summ
from app.summarize import parse_json_reply


def test_parse_plain_json() -> None:
    """Verify plain JSON object string parses cleanly."""
    assert parse_json_reply('{"a": 1}') == {"a": 1}


def test_parse_fenced_json() -> None:
    """Verify JSON wrapped in markdown json fences parses cleanly."""
    reply = '```json\n{"headline": "Test", "bullets": ["One", "Two", "Three"]}\n```'
    assert parse_json_reply(reply) == {
        "headline": "Test",
        "bullets": ["One", "Two", "Three"],
    }


def test_parse_json_with_surrounding_text() -> None:
    """Verify JSON with extra prose before and after still parses."""
    reply = 'Here is the summary:\n{"a": 1, "b": "ok"}\nHope this helps!'
    assert parse_json_reply(reply) == {"a": 1, "b": "ok"}


def test_parse_garbage_returns_none() -> None:
    """Verify non-JSON text returns None."""
    assert parse_json_reply("not json at all") is None


def test_summarize_articles_rejects_blank_and_filters_bullets(tmp_path: Path) -> None:
    """Verify blank headlines or empty bullets are skipped and non-string items stripped."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "summ_guard.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()
        src = db.insert_source("Test", "newsapi://test", "World")
        db.insert_article(src, "https://example.com/1", "A1", "Body", "2026-12-19")
        db.insert_article(src, "https://example.com/2", "A2", "Body", "2026-12-19")

        replies = iter([
            json.dumps({"headline": "   ", "bullets": ["Valid."]}),
            json.dumps({"headline": "  Clean Headline  ", "bullets": ["  Point one. ", "", 42]}),
        ])
        with patch.object(summ, "ask_llm", side_effect=lambda *_: next(replies)):
            count = summ.summarize_articles(limit=5)
        assert count == 1
        conn = db.get_conn()
        rows = conn.execute("SELECT id, summary_json FROM articles ORDER BY id").fetchall()
        conn.close()
        assert rows[0]["summary_json"] is None
        saved = json.loads(rows[1]["summary_json"])
        assert saved["headline"] == "Clean Headline"
        assert saved["bullets"] == ["Point one."]
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_summarize_stories_sanitizes_bullets_and_sources(tmp_path: Path) -> None:
    """Verify multi-source synthesis strips blank/invalid bullets, bad IDs, and blank disagreements."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "story_sanitize.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()
        src = db.insert_source("Wire", "newsapi://wire", "World")
        db.insert_article(src, "https://example.com/s1", "S1", "Body", "2026-12-21")
        db.insert_article(src, "https://example.com/s2", "S2", "Body", "2026-12-21")
        db.save_article_summary(1, json.dumps({"headline": "H1", "bullets": ["B1"]}))
        db.save_article_summary(2, json.dumps({"headline": "H2", "bullets": ["B2"]}))
        st_id = db.create_story("S1", "World")
        db.assign_article_to_story(1, st_id)
        db.assign_article_to_story(2, st_id)

        reply = json.dumps({
            "headline": "  Merged Headline  ",
            "tldr": "  Merged summary. ",
            "bullets": [
                "not-a-dict",
                {"text": "   ", "sources": ["a1"]},
                {"text": "  Kept point. ", "sources": ["a1", "a99", 5]},
            ],
            "disagreements": ["", "  Tone differed. ", 123],
        })
        with patch.object(summ, "ask_llm", return_value=reply):
            assert summ.summarize_stories() == 1

        saved = json.loads(db.get_story(st_id)["summary_json"])
        assert saved["headline"] == "Merged Headline"
        assert saved["tldr"] == "Merged summary."
        assert saved["bullets"] == [{"text": "Kept point.", "sources": ["a1"]}]
        assert saved["disagreements"] == ["Tone differed."]
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_single_article_story_synthesis_and_non_dict_guard(tmp_path: Path) -> None:
    """Verify single-article synthesis and non-dict summary_json skipping."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "single_story.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()
        src = db.insert_source("Wire", "newsapi://wire", "World")

        db.insert_article(src, "https://example.com/1", "Good Title", "Body", "2026-12-27")
        db.save_article_summary(1, json.dumps({"headline": "Good Story", "bullets": ["Point A.", "", 123]}))
        st_good = db.create_story("Good Title", "World")
        db.assign_article_to_story(1, st_good)

        db.insert_article(src, "https://example.com/2", "Bad Title", "Body", "2026-12-27")
        db.save_article_summary(2, json.dumps(["not", "a", "dict"]))
        st_bad = db.create_story("Bad Title", "World")
        db.assign_article_to_story(2, st_bad)

        with patch.object(summ, "ask_llm", side_effect=AssertionError("LLM must not run")):
            assert summ.summarize_stories() == 1

        saved = json.loads(db.get_story(st_good)["summary_json"])
        assert saved["headline"] == "Good Story"
        assert saved["tldr"] == "Point A."
        assert saved["bullets"] == [{"text": "Point A.", "sources": ["a1"]}]
        assert db.get_story(st_bad)["summary_json"] is None
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig


def test_summarize_zero_limit_and_corrupt_article_json(tmp_path: Path) -> None:
    """Verify limit<=0 skips LLM and corrupt article summary_json is skipped safely."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "corrupt_art.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()
        src = db.insert_source("Wire", "newsapi://wire", "World")

        with patch.object(summ, "ask_llm", side_effect=AssertionError("Must not call LLM")):
            assert summ.summarize_articles(limit=0) == 0
            assert summ.summarize_articles(limit=-3) == 0

        db.insert_article(src, "https://example.com/c1", "Corrupt Single", "Body", "2027-01-02")
        db.save_article_summary(1, "{not-json")
        st_single = db.create_story("Corrupt Single", "World")
        db.assign_article_to_story(1, st_single)

        db.insert_article(src, "https://example.com/c2", "Good 1", "Body", "2027-01-02")
        db.insert_article(src, "https://example.com/c3", "Good 2", "Body", "2027-01-02")
        db.insert_article(src, "https://example.com/c4", "Corrupt Multi", "Body", "2027-01-02")
        db.save_article_summary(2, json.dumps({"headline": "G1", "bullets": ["B1"]}))
        db.save_article_summary(3, json.dumps({"headline": "G2", "bullets": ["B2"]}))
        db.save_article_summary(4, "{broken")
        st_multi = db.create_story("Multi", "World")
        db.assign_article_to_story(2, st_multi)
        db.assign_article_to_story(3, st_multi)
        db.assign_article_to_story(4, st_multi)

        reply = json.dumps({
            "headline": "Merged Valid",
            "tldr": "Two valid articles merged.",
            "bullets": [{"text": "Fact.", "sources": ["a1", "a2"]}],
            "disagreements": [],
        })
        with patch.object(summ, "ask_llm", return_value=reply):
            assert summ.summarize_stories() == 1

        assert db.get_story(st_single)["summary_json"] is None
        saved = json.loads(db.get_story(st_multi)["summary_json"])
        assert saved["id_map"] == {"a1": 2, "a2": 3}
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig
