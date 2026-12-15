# Wireline

**Wireline** is a Python-first news aggregator and story-level briefing app. It collects articles from multiple RSS feeds, groups coverage of the same event into unified stories, and uses Google Gemini to write concise, source-cited briefings—presented in a compact digital newspaper interface.

---

## Key Features

- **Multi-Source RSS Ingestion:** Fetches up to 10 recent articles per feed across 8 configured outlets (BBC World, BBC Tech, BBC Business, BBC Sport, The Hindu, TechCrunch, The Guardian World, and Al Jazeera), extracts clean article text with `trafilatura`, and captures article images (`og:image` metadata with RSS thumbnail fallback).
- **Event Clustering:** Groups related articles published within a 48-hour window into shared **stories** using stop-word filtering and Jaccard keyword similarity (`>= 0.35` threshold).
- **Two-Stage Gemini Summarization:**
  1. Summarizes individual articles into a concise headline and 3 short bullets (`MAX_ARTICLES_PER_RUN` batch limit).
  2. Synthesizes multi-article stories into a one-sentence TL;DR, 3–5 cited takeaways (`[1]`, `[2]`), and a **"Where reports differ"** section when outlets disagree (single-article stories skip the second LLM call).
- **Editorial Newspaper UI:** Server-rendered Flask + Jinja2 frontend featuring an asymmetric lead-and-rail layout, responsive two-column feed with infinite scroll (`/api/stories`), inline citation jumps, and direct links to original reporting.
- **Scheduled Pipeline:** Built-in `APScheduler` runner executes ingestion, summarization, and clustering every 30 minutes without overlapping runs.

---

## Architecture

```text
RSS Feeds (8 sources)
        │
        ▼
  app/ingest.py      ──▶  feedparser + requests + trafilatura (text & image_url)
        │
        ▼
  app/db.py          ──▶  SQLite (sources, articles, stories)
        │
        ▼
  app/summarize.py   ──▶  Per-article summaries via Gemini (app/llm.py)
        │
        ▼
  app/cluster.py     ──▶  48h Jaccard title clustering into stories
        │
        ▼
  app/summarize.py   ──▶  Multi-source story synthesis + citation id_map
        │
        ▼
  app/web.py         ──▶  Flask UI (/, /story/<id>, /api/stories)
```

---

## Tech Stack

| Layer | Tool |
|---|---|
| Language | Python 3.11+ |
| Database | SQLite (`sqlite3`) |
| Ingestion | `feedparser`, `requests`, `trafilatura` |
| LLM | Google Gemini (`google-genai`) |
| Web & Templates | `Flask`, `Jinja2` |
| Scheduler | `APScheduler` |
| Testing | `pytest` |

---

## Project Structure

```text
.
├── design.md                   # Editorial UI design direction
├── implementation.md           # Step-by-step MVP build guide
├── mvp.md                      # Full product & architecture plan
└── news_app/
    ├── .env.example            # Environment variable template
    ├── requirements.txt
    ├── app/
    │   ├── config.py           # Env settings & RSS feed list
    │   ├── db.py               # SQLite schema & parameterized queries
    │   ├── ingest.py           # RSS fetch, text extraction & image discovery
    │   ├── llm.py              # Gemini client with retry handling
    │   ├── cluster.py          # Keyword extraction & Jaccard clustering
    │   ├── summarize.py        # Article & story summarization + JSON parsing
    │   ├── pipeline.py         # End-to-end pipeline runner
    │   ├── scheduler.py        # 30-minute BlockingScheduler runner
    │   └── web.py              # Flask routes & /api/stories pagination
    ├── templates/
    │   ├── base.html           # Masthead, tokens & newspaper layout styles
    │   ├── index.html          # Lead/rail feed + infinite scroll
    │   └── story.html          # Story briefing, citations & sources
    └── tests/
        ├── test_cluster.py     # Clustering unit tests
        └── test_json_parse.py  # LLM JSON reply parser tests
```

---

## Quickstart

1. **Create a virtual environment and install dependencies:**
   ```powershell
   cd news_app
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   Copy `news_app/.env.example` to `news_app/.env` and add your Gemini API key:
   ```env
   GEMINI_API_KEY=your_key_here
   MODEL_NAME=gemini-3.5-flash-lite
   DB_PATH=data/news.db
   MAX_ARTICLES_PER_RUN=30
   ```

3. **Run the pipeline once to ingest and summarize articles:**
   ```powershell
   python -m app.pipeline
   ```

4. **Start the web interface:**
   ```powershell
   python -m app.web
   ```
   Open **http://127.0.0.1:5000** in your browser.

5. **Run the background scheduler (optional, runs every 30 minutes):**
   ```powershell
   python -m app.scheduler
   ```

6. **Run tests:**
   ```powershell
   pytest -v
   ```

---

## Safety & Design Practices

- **Prompt Injection Defense:** Article titles and bodies are passed strictly in the user message, while system instructions restrict the model to the provided text.
- **Cost Controls:** Already-summarized articles are skipped, and `summarized_count` prevents re-summarizing stories until new articles join.
- **Safe Rendering & SQL:** All SQL queries use `?` placeholders; Jinja2 auto-escaping is preserved across all templates, and infinite-scroll DOM nodes are built via `textContent` rather than `innerHTML`.
