import re

from app.db import (
    assign_article_to_story,
    create_story,
    get_articles_without_story,
    get_recent_story_articles,
)

STOP_WORDS: set[str] = {
    "the",
    "a",
    "an",
    "of",
    "in",
    "on",
    "to",
    "for",
    "and",
    "is",
    "at",
    "as",
    "by",
    "with",
}


_PUBLISHER_SUFFIX_RE = re.compile(r"\s+(?:-|–|—|\|)\s+[^-|–—|]{2,40}$")


def keywords(title: str | None) -> set[str]:
    """Lowercase, strip publisher suffix and punctuation, drop stop words and short words."""
    if not title or not isinstance(title, str):
        return set()
    without_publisher = _PUBLISHER_SUFFIX_RE.sub("", title.strip())
    cleaned = re.sub(r"[^a-z0-9\s]", " ", without_publisher.lower())
    return {
        word
        for word in cleaned.split()
        if len(word) >= 4 and word not in STOP_WORDS
    }


def similarity(a: set[str], b: set[str]) -> float:
    """Return Jaccard similarity between two sets, or 0.0 if union is empty."""
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def cluster_articles() -> int:
    """Assign every article without a story to a story and return new story count."""
    unassigned = get_articles_without_story()
    recent = get_recent_story_articles(48)
    recent_pool: list[tuple[int, set[str]]] = [
        (int(row["story_id"]), kw)
        for row in recent
        if row["story_id"] is not None and (kw := keywords(row["title"]))
    ]

    new_stories = 0
    for article in unassigned:
        article_kw = keywords(article["title"])
        best_score = 0.0
        best_story_id: int | None = None

        if article_kw:
            for story_id, recent_kw in recent_pool:
                score = similarity(article_kw, recent_kw)
                if score > best_score:
                    best_score = score
                    best_story_id = story_id

        if best_score >= 0.35 and best_story_id is not None:
            target_story_id = best_story_id
        else:
            target_story_id = create_story(article["title"], article["category"])
            new_stories += 1

        assign_article_to_story(int(article["id"]), target_story_id)
        if article_kw:
            recent_pool.append((target_story_id, article_kw))

    return new_stories
