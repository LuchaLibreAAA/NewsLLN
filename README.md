<div align="center">

<img src="news_app/static/images/wireline-logo.jpg" alt="Wireline Logo" width="160" />

#Wireline

### *NewsAPI-Powered Aggregator & Gemini Briefing Newspaper*

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![NewsAPI](https://img.shields.io/badge/NewsAPI-v2-1E40AF?style=for-the-badge)](https://newsapi.org/)
[![Google Gemini](https://img.shields.io/badge/Google%20Gemini-3.5%20Flash--Lite-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![Flask](https://img.shields.io/badge/Flask-3.1-000000?style=for-the-badge&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![SQLite](https://img.shields.io/badge/SQLite-Embedded-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Redis](https://img.shields.io/badge/Redis-Cached-DC382D?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io/)
[![APScheduler](https://img.shields.io/badge/Scheduler-Every%2030m-D9381E?style=for-the-badge)](https://apscheduler.readthedocs.io/)
[![Tests](https://img.shields.io/badge/pytest-40%20passing-2EA44F?style=for-the-badge&logo=pytest&logoColor=white)](news_app/tests)
[![GitHub](https://img.shields.io/badge/Repo-NewsLLN-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/LuchaLibreAAA/NewsLLN)

*Collects reporting from NewsAPI across global categories, clusters articles about the same event, and synthesizes cited, compact briefings—so you get the facts fast and know exactly where each claim came from.*

[Features](#-features) • [Architecture](#-architecture) • [Topic Roster](#-newsapi-topic-roster) • [Design](#-editorial-design-system) • [Quickstart](#-quickstart) • [API](#-web-routes--api) • [FAQ](#-troubleshooting--faq) • [Roadmap](#-roadmap)

</div>

---

> [!NOTE]
> **Editorial Design Philosophy:** Wireline pairs a calm `#F9F8F6` newsprint canvas, `#121212` ink typography (`Newsreader` + `Inter` + `JetBrains Mono`), and a disciplined `#D9381E` vermilion accent—built for scannability without clutter or generic chatbot chrome.

## ✨ Features

| Feature | What It Does |
|---|---|
| 📡 **NewsAPI v2 Ingestion** | Polls 5 NewsAPI topic streams (`top-headlines` & `everything`), extracts full article text via `trafilatura` when available, and falls back gracefully to NewsAPI descriptions/snippets. |
| 🖼️ **Photos-First + Fallback Art** | Prioritizes `urlToImage` / `og:image` stories first in the feed and provides clean category SVG fallback illustrations so every card stays uniform. |
| 🔍 **Live Search & On-Demand Sync** | `/api/search` queries both local summarized briefings and live NewsAPI `/v2/everything` results (Redis-cached), with one-click **Summarize into Wireline**. |
| 🧩 **Event-Level Clustering** | Groups articles covering the same story within a **48-hour** window using stop-word stripping and **Jaccard keyword similarity** (`>= 0.35`). |
| 🤖 **Gemini Briefings & Chatbot** | Two-stage Gemini summarization plus **Ask Wireline** grounded news Q&A powered by a dedicated `GEMINI_CHAT_API_KEY`. |
| 📰 **Editorial UI + Dark Mode** | Newsprint/dark-mode newspaper interface with continuous Redis-cached infinite scroll and citation-linked detail pages (`/story/<id>`). |

---

## 🏗️ Architecture

```mermaid
flowchart LR
    A["📡 NewsAPI v2<br/>(top-headlines & everything)"] --> B["📥 app/ingest.py<br/>NewsAPI + trafilatura + urlToImage"]
    B --> C[("🗄️ SQLite<br/>news_app/data/news.db")]
    C --> D["🧠 app/summarize.py<br/>Per-article 3-bullet summary"]
    D <--> E["✨ app/llm.py<br/>Google Gemini API + Redis cache"]
    D --> C
    C --> F["🧩 app/cluster.py<br/>48h Jaccard Similarity ≥ 0.35"]
    F --> C
    C --> G["📝 app/summarize.py<br/>Multi-source synthesis + id_map"]
    G <--> E
    G --> H["🌐 app/web.py<br/>Flask + /api/stories + /api/search + /api/chat"]
    I["⏱️ app/scheduler.py<br/>APScheduler (30m)"] -. triggers .-> B
```

<details>
<summary><b>End-to-End Sequence Diagram</b> (NewsAPI Ingestion → Clustering → Infinite Scroll)</summary>

```mermaid
sequenceDiagram
    autonumber
    participant S as ⏱️ Scheduler / CLI
    participant I as 📥 NewsAPI & Extract
    participant DB as 🗄️ SQLite
    participant G as ✨ Gemini API
    participant W as 🌐 Flask UI + Redis

    S->>I: Run ingest_all() across NewsAPI topics
    I->>DB: Save article body, urlToImage & source
    S->>G: Summarize up to MAX_ARTICLES_PER_RUN articles
    G-->>DB: Store 3-bullet article summary_json
    S->>DB: Cluster unassigned articles (48h Jaccard ≥ 0.35)
    S->>G: Synthesize multi-source stories with id_map
    G-->>DB: Store story TL;DR, bullets & disagreements
    W->>DB: Load initial 8 stories on GET / (cached in Redis)
    W->>DB: Load next pages via GET /api/stories & live /api/search
```

</details>

---

## 📡 NewsAPI Topic Roster

<details open>
<summary><b>5 NewsAPI Streams Across 5 Categories</b> (configured in <code>news_app/app/config.py</code>)</summary>

| Stream | Category | Endpoint | Query / Params |
|---|---|---|---|
| **Global Headlines** | `World` | `top-headlines` | `category=general, language=en` |
| **India News** | `India` | `everything` | `q=India, language=en, sortBy=publishedAt` |
| **Technology** | `Tech` | `top-headlines` | `category=technology, language=en` |
| **Business** | `Business` | `top-headlines` | `category=business, language=en` |
| **Sports** | `Sports` | `top-headlines` | `category=sports, language=en` |


> To customize topics or queries, edit `NEWSAPI_TOPICS` in `news_app/app/config.py`. Topic fetches and search queries are cached in Redis for 15 minutes to minimize NewsAPI quota usage.

</details>

---

## 🎨 Editorial Design System

| Token | Value | Role |
|---|---|---|
| **Newsprint** | `#F9F8F6` | Page canvas background |
| **Paper White** | `#FFFFFF` | Quiet inset briefing & difference boxes |
| **Ink** | `#121212` | Primary headlines, body copy, and masthead |
| **Charcoal** | `#625F5A` | Secondary summaries and tabular metadata |
| **Vermilion** | `#D9381E` | Lead markers, hover/focus underlines, citation focus, and left rules |
| **Hairline Rule** | `rgba(18, 18, 18, 0.10)` | Story boundaries and vertical rail dividers |

- **Typography:** `Newsreader` (headlines & masthead), `Inter` (briefings & takeaways, max `65ch`), and `JetBrains Mono` (`tabular-nums` metadata and source badges).
- **Responsive Layout & Accessibility:** Collapses the asymmetric hero + rail and 2-column feed cleanly to 1 column below `820px`, uses semantic `<article>`/`<section>` landmarks, and provides `#D9381E` `:focus-visible` keyboard rings.

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| 🐍 **Runtime** | Python `3.11+` | Core application & pipeline |
| 🗄️ **Database** | `sqlite3` | Stores `sources`, `articles`, and `stories` |
| 📰 **Ingestion** | `requests`, `trafilatura` | NewsAPI v2 fetching, HTML text extraction, and image discovery |
| ✨ **LLM SDK** | `google-genai` (`gemini-3.5-flash-lite`) | Structured JSON summaries with retry backoff |
| 🌐 **Web UI** | `Flask`, `Jinja2`, `gunicorn` | Server-rendered newspaper templates, JSON APIs & production WSGI server |
| ⚡ **Cache** | `redis` | Optional remote/local Redis caching for feeds, stories, NewsAPI & LLM calls |
| ⏱️ **Jobs** | `APScheduler` | 30-minute background ingestion/summarization loop |
| ⚙️ **Config** | `python-dotenv` | `.env` secret & runtime configuration loading |
| 🧪 **Testing** | `pytest` | 40 offline unit & route tests covering clustering, config, DB, Redis, NewsAPI, LLM, pipeline, chat & Flask |

---

## 🗄️ Database Schema

<details>
<summary><b>3 Core SQLite Tables</b> (<code>sources</code>, <code>articles</code>, <code>stories</code>)</summary>

| Table | Key Columns | Purpose |
|---|---|---|
| **`sources`** | `id`, `name`, `feed_url` (unique), `category` | Configured NewsAPI publishers/topic keys and category labels |
| **`articles`** | `id`, `source_id`, `url` (unique), `title`, `body`, `published_at`, `image_url`, `summary_json`, `story_id`, `created_at` | Extracted article text, photo URL, per-article summary, and story assignment |
| **`stories`** | `id`, `title`, `category`, `summary_json`, `article_count`, `first_seen`, `last_updated`, `summarized_count` | Clustered events; re-summarizes only when `article_count > summarized_count` |

```mermaid
erDiagram
    SOURCES ||--o{ ARTICLES : publishes
    STORIES ||--o{ ARTICLES : groups
    SOURCES {
        int id PK
        text name
        text feed_url UK
        text category
    }
    ARTICLES {
        int id PK
        int source_id FK
        text url UK
        text title
        text image_url
        text summary_json
        int story_id FK
    }
    STORIES {
        int id PK
        text title
        text category
        text summary_json
        int article_count
        int summarized_count
    }
```

</details>

---

## 🚀 Quickstart

### 1. Clone & Set Up Environment

```powershell
git clone https://github.com/LuchaLibreAAA/NewsLLN.git
cd NewsLLN\news_app

python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Your API Keys

Copy `.env.example` to `.env` and fill in your keys:

```powershell
Copy-Item .env.example .env
```

```env
NEWSAPI_KEY=your_newsapi_key_here
GEMINI_API_KEY=your_key_here
GEMINI_CHAT_API_KEY=your_chat_backup_key_here
MODEL_NAME=gemini-3.5-flash-lite
DB_PATH=data/news.db
MAX_ARTICLES_PER_RUN=30
REDIS_URL=redis://localhost:6379/0
REDIS_TTL_SECONDS=1800
```

| Variable | Default | Description |
|---|---|---|
| `NEWSAPI_KEY` | *(required)* | NewsAPI v2 key used by `app/ingest.py` (`top-headlines` & `everything`) |
| `NEWSAPI_BASE_URL` | `https://newsapi.org/v2` | Base URL for NewsAPI v2 requests |
| `GEMINI_API_KEY` | *(required)* | Primary Google Gemini API key for article & story summarization |
| `GEMINI_CHAT_API_KEY` | `""` | Optional dedicated Gemini backup key used exclusively by `Ask Wireline` chat (`app/chat.py`) |
| `MODEL_NAME` | `gemini-3.5-flash-lite` | Gemini model ID passed to `generate_content()` |
| `DB_PATH` | `data/news.db` | SQLite database file path |
| `MAX_ARTICLES_PER_RUN` | `30` | Maximum unsummarized articles processed per pipeline run |
| `REDIS_URL` | `""` | Local or remote Redis connection URL (`redis://` or TLS `rediss://` e.g. Upstash/Redis Cloud) |
| `REDIS_TTL_SECONDS` | `1800` | Default cache TTL (seconds) for paginated feed & story responses |

> [!IMPORTANT]
> Never commit `.env` or `data/news.db`—both are excluded by `.gitignore`.

### 3. Run the Pipeline & Web App

```powershell
# 1. Ingest articles, summarize via Gemini, cluster & synthesize stories
python -m app.pipeline

# 2. Launch the web newspaper at http://127.0.0.1:5000
python -m app.web
```

Example pipeline output:
```text
Ingested 37 new articles.
Summarized 30 articles.
Created 36 new stories.
Summarized 30 stories.
```

### 4. Run on a 30-Minute Schedule *(Optional)*

```powershell
python -m app.scheduler
```

| Command | Purpose |
|---|---|
| `python -m app.pipeline` | Run ingest → summarize → cluster → synthesize once |
| `python -m app.web` | Serve the Flask newspaper UI on `http://127.0.0.1:5000` |
| `python -m app.scheduler` | Run `run_pipeline()` immediately, then every 30 minutes |

### 5. Run Tests

```powershell
pytest -v
```

- `tests/test_cluster.py` — validates trailing publisher-suffix stripping, keyword extraction, empty/identical/disjoint Jaccard edge cases, and `>= 0.35` vs `< 0.35` title clustering thresholds.
- `tests/test_json_parse.py` — validates plain JSON, fenced ```` ```json ```` replies, noisy surrounding prose, non-JSON fallback (`None`), and blank-headline / non-string-bullet guards in `summarize_articles()`.
- `tests/test_db.py` — validates source deduplication, article insertion, story lifecycle, SQLite offset pagination, and image-first sorting.
- `tests/test_ingest_newsapi.py` — validates NewsAPI `top-headlines` & `everything` ingestion, snippet fallback, and Redis response caching.
- `tests/test_web_and_ingest.py` — validates image URL extraction/safety, `/health`, `/`, `/api/stories`, `/api/search`, `/api/search/ingest` sync lock, `/favicon.ico`, editorial `404` responses, `/story/<id>`, and XSS escaping.
- `tests/test_cache.py` — validates Redis status/versioning, LLM API skip on cache hit, and `/api/stories` + `/story/<id>` Redis serving with zero repeat DB hits.
- `tests/test_chat.py` — validates `/api/chat` story grounding and strict isolation of `GEMINI_CHAT_API_KEY`.
- `tests/test_llm.py` — validates Gemini API key checks, retry backoff, and empty-response errors.
- `tests/test_pipeline.py` — validates `run_pipeline()` stage ordering and `start_scheduler()` 30-minute interval registration.
- `tests/test_config.py` — validates safe integer env parsing (`_env_int`) for blanks, invalid values, and lower bounds.
- All **40** unit and route tests run **100% offline** with no network or Gemini API calls.

---

## 🖼️ Image Extraction & Rendering

- **Primary Source (`urlToImage` / `og:image`):** `app/ingest.py` reads NewsAPI's `urlToImage` first and falls back to `trafilatura.extract_metadata()` `og:image` from article HTML.
- **Category SVG Fallback:** Stories without external photos render crisp category-specific `/fallback-image/<category>.svg` illustrations, and `onerror` swaps broken remote images cleanly.

### 6. Deploy on Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/LuchaLibreAAA/NewsLLN)

This repository includes [render.yaml](render.yaml) to provision both:
- **`wireline-news`** — Python Web Service (`gunicorn app.web:app`, `/health` check, background sync enabled via `ENABLE_BACKGROUND_SYNC=true`)
- **`wireline-redis`** — Managed Redis-compatible Key Value cache (`REDIS_URL` wired automatically)

When prompted on Render, enter your `NEWSAPI_KEY`, `GEMINI_API_KEY`, and optional `GEMINI_CHAT_API_KEY` (dedicated chat backup key), then deploy.

---

## 🧩 Story Clustering Logic

Wireline groups related reporting in plain Python (`news_app/app/cluster.py`) without heavy embedding dependencies:

1. **Tokenization (`keywords`):** Strips trailing publisher suffixes (`- Outlet`, `– Outlet`, `— Outlet`, `| Outlet`), lowercases titles, strips punctuation, drops common stop words (`the`, `and`, `for`, `with`, etc.), and discards words shorter than **4 characters**.
2. **Comparison (`similarity`):** Computes Jaccard similarity (`|A ∩ B| / |A ∪ B|`) against story-assigned articles from the last **48 hours**.
3. **Assignment (`cluster_articles`):** Attaches an article to the best-matching story if similarity is **`>= 0.35`**; otherwise creates a new story and updates `article_count` and `last_updated`.

---

## 🌐 Web Routes & API

| Route | Type | Description |
|---|---|---|
| `GET /` | HTML | Latest edition feed (`1` lead story, `3` supporting rail stories, `4` initial grid stories + infinite scroll). |
| `GET /about` | HTML | Creator profile (**SG**) and GitHub repository links. |
| `GET /story/<id>` | HTML | Full story briefing: hero image, TL;DR, cited takeaways (`[1]` `[2]`), **Where reports differ**, and numbered source links. Returns `404` if missing. |
| `GET /api/stories?offset=8&limit=8` | JSON | Paginated story cards (`stories`, `has_more`, `next_offset`, `cache`) powering infinite scroll. |
| `GET /api/search?q=ai` | JSON | Searches local briefings plus live NewsAPI `/v2/everything` articles (Redis-cached). |
| `POST /api/search/ingest` | JSON | Ingests and summarizes up to 5 NewsAPI articles for a query; guarded by a sync lock (`409` if busy) and returns `cache_version`. |
| `GET /api/status` | JSON | Returns `story_count`, `article_count`, `syncing`, and Redis connectivity status. |
| `POST /api/sync` | JSON | Triggers a non-blocking background pipeline sync (`202` started, `200` already syncing). |
| `POST /api/chat` | JSON | Grounded **Ask Wireline** chatbot Q&A across briefings or scoped to a single `story_id`. |
| `GET /fallback-image/<category>.svg` | SVG | Generates uniform category fallback artwork when external photos are unavailable. |
| `GET /favicon.ico` | 302 | Redirects browser favicon requests to `static/images/wireline-logo.jpg`. |
| `404 / 500 Handlers` | HTML/JSON | Renders `templates/404.html` for missing pages, JSON errors for `/api/*`, and sets `X-Content-Type-Options: nosniff`. |
| `GET /health` | JSON | Health check returning `{"status": "ok", "redis": "connected|unconfigured|unavailable"}`. |

- **Infinite Scroll & Remote Redis Caching:** `/` renders the first **8** stories (`1` lead + `3` rail + `4` archive cards), then continuously loads batches of 8 via `IntersectionObserver` (`500px` root margin), viewport auto-fill, and scroll fallback. All feed pages, story briefings, NewsAPI queries (15m TTL), seen URLs (24h TTL), and Gemini responses (7d TTL) are cached in Redis when `REDIS_URL` is configured (`X-Cache: HIT|MISS|BYPASS`), with automatic version bumping (`wireline:feed:version`) and page pre-warming after each pipeline run.
- **Citation Jumps & `id_map`:** Each story stores an `id_map` (e.g., `{"a1": 14, "a2": 19}`) so `app/web.py` resolves LLM citation IDs into sequential `[1]`, `[2]` superscript anchors pointing to `#source-1`, `#source-2`.

<details>
<summary><b>Sample JSON Schema</b> (Story Briefing & API Card)</summary>

**Stored Story Summary (`stories.summary_json`)**
```json
{
  "headline": "India clinches Test series against Australia",
  "tldr": "India secured a decisive series win following strong performances in Sydney.",
  "bullets": [
    { "text": "India won the deciding match on the final day.", "sources": ["a1", "a2"] }
  ],
  "disagreements": [
    "Outlet A emphasized bowling depth while Outlet B focused on top-order batting."
  ],
  "id_map": { "a1": 14, "a2": 19 }
}
```

**Infinite Scroll API Response (`GET /api/stories?offset=8&limit=8`)**
```json
{
  "stories": [
    {
      "id": 30,
      "url": "/story/30",
      "headline": "Example story headline",
      "tldr": "One-sentence summary of the briefing.",
      "category": "World",
      "article_count": 2,
      "last_updated": "2026-12-15 14:48:51",
      "image_url": "https://example.com/photo.jpg"
    }
  ],
  "has_more": true,
  "next_offset": 16,
  "cache": "HIT"
}
```

</details>

<details>
<summary><b>LLM Prompt Contracts & Resilient JSON Parsing</b> (<code>app/summarize.py</code>)</summary>

- **Article Pass:** Instructs Gemini to use *only* the supplied title and body, returning `{"headline": "...", "bullets": ["...", "...", "..."]}`.
- **Story Pass:** Single-article stories copy their article summary with zero extra LLM calls; stories with 2+ articles pass labeled `[a1]`, `[a2]` summaries to synthesize `headline`, `tldr`, cited `bullets`, and `disagreements`, saving `id_map` for clickable source links.
- **Validation Guards:** Rejects `None` parses, blank/whitespace-only `headline` or `tldr` fields, filters article `bullets` to non-empty strings, and skips stories/articles left with empty `bullets`.
- **3-Stage Parser (`parse_json_reply`):** Tries `json.loads()`, strips ```` ```json ```` markdown fences if present, and falls back to extracting the outermost `{ ... }` JSON object.

</details>

---

## 📂 Project Structure

```text
NewsLLN/
├── README.md                   # You are here
├── render.yaml                 # Render Blueprint (Web Service + Key Value cache)
├── design.md                   # Editorial UI design direction
├── implementation.md           # Step-by-step Python MVP spec
├── mvp.md                      # Product vision & V1/V2 architecture
└── news_app/
    ├── .env.example            # Safe environment template
    ├── requirements.txt        # Python dependencies
    ├── app/
    │   ├── cache.py            # Redis client, versioned keys & TTL helpers
    │   ├── chat.py             # Grounded Gemini Q&A assistant
    │   ├── config.py           # Env vars & NewsAPI topic definitions
    │   ├── db.py               # SQLite schema, migrations & queries
    │   ├── ingest.py           # NewsAPI v2 fetch, trafilatura body & image extraction
    │   ├── llm.py              # Google Gemini wrapper with 2x retry
    │   ├── cluster.py          # Stop-word filter & Jaccard clustering
    │   ├── summarize.py        # Per-article & story synthesis + JSON parser
    │   ├── pipeline.py         # Single-run orchestrator
    │   ├── scheduler.py        # 30-minute APScheduler daemon
    │   └── web.py              # Flask routes, search, chat, favicon/404 & Redis API
    ├── static/
    │   └── images/
    │       └── wireline-logo.jpg # Brand logo & favicon asset
    ├── templates/
    │   ├── 404.html            # Editorial 404 not-found page
    │   ├── about.html          # Creator & GitHub links page
    │   ├── base.html           # Masthead, design tokens & CSS grid
    │   ├── index.html          # Asymmetric newspaper feed + infinite scroll
    │   └── story.html          # Briefing detail view + citation anchors
    └── tests/
        ├── test_cache.py           # Redis cache, LLM skip & page hit tests
        ├── test_chat.py            # Grounded chatbot & /api/chat tests
        ├── test_cluster.py         # Keyword & Jaccard similarity tests
        ├── test_config.py          # Safe integer env parsing tests
        ├── test_db.py              # SQLite schema, CRUD & pagination tests
        ├── test_ingest_newsapi.py  # NewsAPI ingestion, fallback & search tests
        ├── test_json_parse.py      # Fenced/noisy LLM JSON parsing tests
        └── test_web_and_ingest.py  # Flask routes, /health & image parsing tests
```

---

## 🔒 Safety & Trust Safeguards

> [!TIP]
> Wireline is engineered around strict trust and cost boundaries:
> - 🛡️ **Prompt Injection Defense:** Article headlines and bodies are always placed in the user prompt—never in system instructions—and the model is instructed to rely solely on the provided text.
> - 💸 **No Duplicate LLM Spend:** Articles with an existing `summary_json` are skipped, single-article stories reuse their article summary with zero extra LLM calls, and stories only re-synthesize when `article_count > summarized_count`.
> - 🧱 **SQL & XSS Safety:** Every SQL query uses `?` placeholders; Jinja2 auto-escaping is active everywhere (no `|safe` on LLM output), and infinite-scroll cards are constructed via safe DOM `textContent` APIs.
> - 📄 **Copyright Respect:** Only concise transformed summaries and attribution links back to original publishers are displayed.

---

## 🛠️ Troubleshooting & FAQ

<details>
<summary><b>Common Setup & Runtime Issues</b></summary>

- **Home page shows `"No summarized stories yet"`:** Run `python -m app.pipeline` first after adding `NEWSAPI_KEY` and `GEMINI_API_KEY` to `news_app/.env` (`list_stories()` only shows stories that have a generated `summary_json`).
- **Gemini `404 NOT_FOUND` on older model IDs:** Keep `MODEL_NAME=gemini-3.5-flash-lite` in `.env` (some older models are unavailable to new API keys).
- **`X-Cache: BYPASS` on API responses:** `REDIS_URL` is optional—when blank or unreachable, Wireline falls back to SQLite gracefully with short timeouts and backoff.
- **`POST /api/search/ingest` returns `409 Conflict`:** Another pipeline sync or topic ingest is currently running; wait for `/api/status` to report `"syncing": false` and retry.
- **Short or partial NewsAPI bodies:** NewsAPI's free tier truncates `content`; Wireline extracts full HTML with `trafilatura` first and falls back to `description + content` when scraping is blocked.
- **PowerShell `Activate.ps1` blocked:** Run directly with `.\venv\Scripts\python.exe -m app.pipeline` and `.\venv\Scripts\python.exe -m app.web` without needing script activation.
- **Only 30 articles summarized per run:** Increase `MAX_ARTICLES_PER_RUN` in `.env` or run `python -m app.pipeline` multiple times; existing summaries are preserved.

</details>

---

## 🗺️ Roadmap

- [x] **MVP:** NewsAPI v2 ingestion, SQLite persistence, Gemini summarization, Jaccard story clustering (with publisher-suffix stripping), editorial UI, dark mode, photos-first sorting, fallback artwork, infinite scroll, and 30m scheduler
- [x] **V1 (Shipped):** Redis caching, category filtering, live NewsAPI search + on-demand ingest, and grounded **Ask Wireline** chatbot (dedicated `GEMINI_CHAT_API_KEY`)
- [ ] **V1.5:** Semantic embeddings clustering (`pgvector` / `sentence-transformers`) and automated LLM faithfulness verification pass
- [ ] **V2:** Deeper bias & perspective comparison, multilingual summaries, and audio briefings

---

## 🤝 Contributing

1. Keep functions concise with Python type hints and one-line docstrings.
2. Never commit `.env`, API keys, or local `data/news.db` files.
3. Run `pytest -v` before opening a pull request.

---

<div align="center">
  <b>🗞️ Wireline</b> — <i>Facts first, sources linked.</i><br/>
  <sub>Built with Python, Flask, SQLite, and Google Gemini • <a href="https://github.com/LuchaLibreAAA/NewsLLN">GitHub Repository</a> • Docs: <a href="mvp.md">mvp.md</a> • <a href="implementation.md">implementation.md</a> • <a href="design.md">design.md</a></sub>
</div>
