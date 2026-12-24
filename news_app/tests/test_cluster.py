from app.cluster import keywords, similarity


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
