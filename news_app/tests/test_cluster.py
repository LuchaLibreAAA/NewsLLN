from pathlib import Path

import app.config as cfg
import app.db as db
from app.cluster import cluster_articles, keywords, similarity


def test_keywords_basic() -> None:
    """Verify keywords lowercases, strips stop words, and drops short words."""
    result = keywords("India wins the Test series against Australia")
    assert "india" in result
    assert "australia" in result
    assert "the" not in result


def test_similarity_identical_and_disjoint() -> None:
    """Verify similarity returns 1.0 for identical sets and 0.0 for disjoint sets."""
    a = {"india", "australia", "cricket"}
    b = {"apple", "iphone", "launch"}
    assert similarity(a, a) == 1.0
    assert similarity(a, b) == 0.0
    assert similarity(set(), set()) == 0.0


def test_similarity_similar_vs_unrelated_titles() -> None:
    """Verify similar titles score >= 0.35 and unrelated titles score < 0.35."""
    t1 = keywords("India wins Test series against Australia in Sydney")
    t2 = keywords("Australia loses Test series to India")
    t3 = keywords("Apple unveils new MacBook Pro laptop with faster chip")
    assert similarity(t1, t2) >= 0.35
    assert similarity(t1, t3) < 0.35


def test_keywords_strips_publisher_suffix() -> None:
    """Verify trailing NewsAPI publisher suffixes are stripped from keywords."""
    kw_dash = keywords("India coal mine rescue continues - Al Jazeera English")
    kw_pipe = keywords("India coal mine rescue continues | BBC News")
    assert kw_dash == kw_pipe
    assert "jazeera" not in kw_dash
    assert "english" not in kw_dash
    assert "india" in kw_dash
    assert "rescue" in kw_dash


def test_keywords_handles_none_and_blank() -> None:
    """Verify None or whitespace-only titles return an empty keyword set."""
    assert keywords(None) == set()
    assert keywords("   ") == set()


def test_cluster_articles_groups_similar_and_separates_unrelated(tmp_path: Path) -> None:
    """Verify cluster_articles groups matching 48h articles and splits unrelated stories."""
    orig = db.DB_PATH
    try:
        db_path = str(tmp_path / "cluster_test.db")
        db.DB_PATH = db_path
        cfg.DB_PATH = db_path
        db.init_db()

        src_a = db.insert_source("Wire A", "newsapi://wire-a", "Sports")
        src_b = db.insert_source("Wire B", "newsapi://wire-b", "Tech")
        db.insert_article(src_a, "https://example.com/1", "India wins Test series against Australia in Sydney", "Body", "2026-12-27")
        db.insert_article(src_a, "https://example.com/2", "Australia loses Test series to India", "Body", "2026-12-27")
        db.insert_article(src_b, "https://example.com/3", "Apple unveils faster quantum laptop chip", "Body", "2026-12-27")

        created = cluster_articles()
        assert created == 2
        assert db.get_articles_without_story() == []

        conn = db.get_conn()
        stories = conn.execute("SELECT id, article_count FROM stories ORDER BY id").fetchall()
        conn.close()
        assert [int(row["article_count"]) for row in stories] == [2, 1]
    finally:
        db.DB_PATH = orig
        cfg.DB_PATH = orig
