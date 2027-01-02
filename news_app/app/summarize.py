import json
import re
from typing import Any

from app.config import MAX_ARTICLES_PER_RUN
from app.db import (
    get_articles_without_summary,
    get_stories_needing_summary,
    get_story_articles,
    save_article_summary,
    save_story_summary,
)
from app.llm import ask_llm

ARTICLE_SYSTEM_PROMPT = """You summarize news articles.
Use ONLY the text given. Do not add facts from your own knowledge.
If something is unclear, leave it out.
Reply with JSON only. No extra text. No markdown.
Format:
{"headline": "max 15 words", "bullets": ["...", "...", "..."]}
Each bullet is one short sentence."""

STORY_SYSTEM_PROMPT = """You write one summary for a news story using several articles.
Use ONLY the article summaries given. Do not add outside facts.
Each bullet must list the article IDs it comes from.
If articles disagree, put the difference in "disagreements".
Reply with JSON only. No extra text. No markdown.
Format:
{"headline": "max 15 words",
 "tldr": "one sentence",
 "bullets": [{"text": "...", "sources": ["a1","a2"]}],
 "disagreements": []}
Use 3 to 5 bullets."""


def parse_json_reply(text: str) -> dict[str, Any] | None:
    """Parse JSON from an LLM reply, returning None if parsing fails."""
    candidates: list[str] = [text.strip()]

    fenced = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    if fenced != candidates[0]:
        candidates.append(fenced.strip())

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidates.append(text[start : end + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return None


def summarize_articles(limit: int | None = None) -> int:
    """Summarize up to limit (default MAX_ARTICLES_PER_RUN) unsummarized articles."""
    batch_limit = MAX_ARTICLES_PER_RUN if limit is None else limit
    if batch_limit <= 0:
        return 0
    articles = get_articles_without_summary(batch_limit)
    count = 0
    for article in articles:
        try:
            user_msg = f"Title: {article['title']}\n\nText: {article['body']}"
            reply = ask_llm(ARTICLE_SYSTEM_PROMPT, user_msg)
            parsed = parse_json_reply(reply)
            if parsed is None:
                print(f"Warning: invalid summary JSON for article {article['id']}")
                continue
            headline = parsed.get("headline")
            raw_bullets = parsed.get("bullets")
            if (
                not isinstance(headline, str)
                or not headline.strip()
                or not isinstance(raw_bullets, list)
            ):
                print(f"Warning: invalid summary JSON for article {article['id']}")
                continue
            bullets = [b.strip() for b in raw_bullets if isinstance(b, str) and b.strip()]
            if not bullets:
                print(f"Warning: empty bullets in summary JSON for article {article['id']}")
                continue
            parsed["headline"] = headline.strip()
            parsed["bullets"] = bullets
            save_article_summary(int(article["id"]), json.dumps(parsed))
            count += 1
        except Exception as exc:
            print(f"Failed summarizing article {article['id']}: {exc}")
    return count


def _sanitize_story_bullets(raw_bullets: Any, valid_ids: set[str]) -> list[dict[str, Any]]:
    """Keep only bullet dicts with non-empty text and filter sources to valid IDs."""
    if not isinstance(raw_bullets, list):
        return []
    cleaned: list[dict[str, Any]] = []
    for item in raw_bullets:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        raw_sources = item.get("sources")
        sources = (
            [s for s in raw_sources if isinstance(s, str) and s in valid_ids]
            if isinstance(raw_sources, list)
            else []
        )
        cleaned.append({"text": text.strip(), "sources": sources})
    return cleaned


def _summarize_single_article_story(story: Any, article: Any) -> bool:
    """Build and save a story summary directly from a single summarized article."""
    if not article["summary_json"]:
        return False
    try:
        art_sum = json.loads(article["summary_json"])
    except (TypeError, json.JSONDecodeError):
        return False
    if not isinstance(art_sum, dict):
        return False
    raw_bullets = art_sum.get("bullets")
    bullets = (
        [b.strip() for b in raw_bullets if isinstance(b, str) and b.strip()]
        if isinstance(raw_bullets, list)
        else []
    )
    raw_headline = art_sum.get("headline")
    headline = (
        (raw_headline.strip() if isinstance(raw_headline, str) and raw_headline.strip() else None)
        or story["title"]
        or article["title"]
    )
    summary = {
        "headline": headline,
        "tldr": bullets[0] if bullets else headline,
        "bullets": [{"text": b, "sources": ["a1"]} for b in bullets],
        "disagreements": [],
        "id_map": {"a1": int(article["id"])},
    }
    save_story_summary(int(story["id"]), json.dumps(summary), headline)
    return True


def summarize_stories() -> int:
    """Summarize stories needing an update and return the count summarized."""
    stories = get_stories_needing_summary()
    count = 0
    for story in stories:
        try:
            articles = get_story_articles(int(story["id"]))
            if not articles:
                continue

            if len(articles) == 1:
                if _summarize_single_article_story(story, articles[0]):
                    count += 1
                continue

            summarized = [a for a in articles if a["summary_json"]]
            if len(summarized) < 2:
                continue

            id_map: dict[str, int] = {}
            lines: list[str] = []
            for art in summarized:
                try:
                    art_sum = json.loads(art["summary_json"])
                except (TypeError, json.JSONDecodeError):
                    continue
                if not isinstance(art_sum, dict):
                    continue
                aid = f"a{len(id_map) + 1}"
                id_map[aid] = int(art["id"])
                raw_bullets = art_sum.get("bullets")
                bullets_str = (
                    " ".join(b for b in raw_bullets if isinstance(b, str))
                    if isinstance(raw_bullets, list)
                    else ""
                )
                lines.append(
                    f"[{aid}] Source: {art['source_name']} | "
                    f"Headline: {art_sum.get('headline', art['title'])} | "
                    f"Bullets: {bullets_str}"
                )
            if len(id_map) < 2:
                continue

            reply = ask_llm(STORY_SYSTEM_PROMPT, "\n".join(lines))
            parsed = parse_json_reply(reply)
            if parsed is None:
                print(f"Warning: invalid story summary JSON for story {story['id']}")
                continue
            headline = parsed.get("headline")
            tldr = parsed.get("tldr")
            bullets = _sanitize_story_bullets(parsed.get("bullets"), set(id_map.keys()))
            if (
                not isinstance(headline, str)
                or not headline.strip()
                or not isinstance(tldr, str)
                or not tldr.strip()
                or not bullets
            ):
                print(f"Warning: invalid story summary JSON for story {story['id']}")
                continue

            raw_disagreements = parsed.get("disagreements")
            disagreements = (
                [d.strip() for d in raw_disagreements if isinstance(d, str) and d.strip()]
                if isinstance(raw_disagreements, list)
                else []
            )
            parsed["headline"] = headline.strip()
            parsed["tldr"] = tldr.strip()
            parsed["bullets"] = bullets
            parsed["disagreements"] = disagreements
            parsed["id_map"] = id_map
            save_story_summary(int(story["id"]), json.dumps(parsed), parsed["headline"])
            count += 1
        except Exception as exc:
            print(f"Failed summarizing story {story['id']}: {exc}")
    return count
