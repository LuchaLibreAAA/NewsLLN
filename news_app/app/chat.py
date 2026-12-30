import json
from typing import Any

import app.config as config
from app.cluster import keywords, similarity
from app.db import get_story, get_story_articles, list_stories
from app.llm import ask_llm

CHAT_SYSTEM_PROMPT = """You are Wireline Assistant, a concise news briefing helper.
Answer the user's question using ONLY the provided Wireline story summaries and source details.
If the provided briefings do not contain the answer, say so clearly without inventing facts.
Keep your reply brief (2 to 4 sentences or short bullet points) and cite story headlines when helpful."""


def _format_story_context(row: Any, include_sources: bool = False) -> tuple[str, dict[str, Any]]:
    """Format a story row into prompt context text and a clickable source dict."""
    summary = json.loads(row["summary_json"])
    if not isinstance(summary, dict):
        raise TypeError("Story summary_json must decode to a JSON object.")
    story_id = int(row["id"])
    headline = summary.get("headline") or row["title"] or "Untitled story"
    tldr = summary.get("tldr", "")
    raw_bullets = summary.get("bullets")
    bullets = (
        [
            b.get("text", "") if isinstance(b, dict) else str(b)
            for b in raw_bullets
        ]
        if isinstance(raw_bullets, list)
        else []
    )
    raw_disagreements = summary.get("disagreements")
    disagreements = (
        [str(d) for d in raw_disagreements if d]
        if isinstance(raw_disagreements, list)
        else []
    )

    lines = [
        f"Story #{story_id} ({row['category'] or 'News'}): {headline}",
        f"TL;DR: {tldr}",
    ]
    if bullets:
        lines.append("Takeaways: " + " | ".join(b for b in bullets if b))
    if disagreements:
        lines.append("Differences: " + " | ".join(disagreements))
    if include_sources:
        articles = get_story_articles(story_id)
        if articles:
            src_names = ", ".join(f"{a['source_name']}: {a['title']}" for a in articles)
            lines.append(f"Sources: {src_names}")

    ref = {"id": story_id, "title": headline, "url": f"/story/{story_id}"}
    return "\n".join(lines), ref


def _select_relevant_stories(question: str, limit: int = 8) -> list[Any]:
    """Select the most relevant summarized stories for a general question."""
    candidates = list_stories(50)
    if not candidates:
        return []
    q_kw = keywords(question)
    if not q_kw:
        return list(candidates[:limit])

    scored: list[tuple[float, int, Any]] = []
    q_lower = question.lower()
    for idx, row in enumerate(candidates):
        try:
            summary = json.loads(row["summary_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(summary, dict):
            continue
        text = f"{summary.get('headline', '')} {summary.get('tldr', '')} {row['category'] or ''}"
        score = similarity(q_kw, keywords(text))
        if any(tok in text.lower() for tok in q_kw) or (row["category"] and row["category"].lower() in q_lower):
            score += 0.25
        scored.append((score, -idx, row))

    scored.sort(reverse=True)
    top = [item[2] for item in scored if item[0] > 0][:limit]
    return top if top else list(candidates[:limit])


def answer_question(question: str, story_id: int | None = None) -> dict[str, Any]:
    """Answer a question grounded in Wireline briefings and return answer + story links."""
    cleaned = question.strip()[:500]
    if not cleaned:
        raise ValueError("Question must not be empty.")

    context_blocks: list[str] = []
    refs: list[dict[str, Any]] = []

    if story_id is not None:
        row = get_story(story_id)
        if row is None or not row["summary_json"]:
            raise LookupError(f"Story {story_id} not found.")
        try:
            block, ref = _format_story_context(row, include_sources=True)
        except (TypeError, json.JSONDecodeError) as exc:
            raise LookupError(f"Story {story_id} summary is unavailable.") from exc
        context_blocks.append(block)
        refs.append(ref)
    else:
        rows = _select_relevant_stories(cleaned)
        for row in rows:
            try:
                block, ref = _format_story_context(row)
                context_blocks.append(block)
                refs.append(ref)
            except (TypeError, json.JSONDecodeError):
                continue
        if not context_blocks:
            return {
                "answer": "No summarized briefings are available yet. Run or refresh the news pipeline first.",
                "sources": [],
            }

    user_prompt = (
        "Briefings:\n\n"
        + "\n\n---\n\n".join(context_blocks)
        + f"\n\nUser question: {cleaned}"
    )
    chat_key = config.GEMINI_CHAT_API_KEY or config.GEMINI_API_KEY
    reply = ask_llm(CHAT_SYSTEM_PROMPT, user_prompt, api_key=chat_key)
    return {"answer": reply.strip(), "sources": refs[:5]}
