# News Summary App: Implementation Guide (Python MVP)

> This file is written for an AI coding assistant. Follow it **in order**.
> Do **one step at a time**. Finish a step, run its check, then go to the next.
> This is a **Python-first** project. All app logic, including the website, is written in Python.

---

## Rules for the AI assistant (read first)

1. Language is **Python 3.11 or newer**. Do NOT write the app in JavaScript or TypeScript.
2. Python libraries are allowed (see section 2). Keep the code itself plain Python.
3. Do NOT add features that are not in this file.
4. Do NOT rename files, folders, tables, columns, or functions. Use the exact names written here.
5. Keep code simple. Short functions. Type hints on every function. One-line docstring on every function.
6. Never put API keys in code. Read them from `.env`.
7. If something is unclear, choose the simplest option and write a `# TODO:` comment.
8. After each step, run the "Done when" check. If it fails, fix it before moving on.

---

## 1. What we are building

An app that:
1. Reads news from RSS feeds.
2. Saves articles in a database.
3. Asks an LLM to write a short summary of each article (3 bullets).
4. Groups articles about the same event into one **story**.
5. Asks the LLM to write one summary for the whole story.
6. Shows the stories on a simple website, with links to the original articles.

---

## 2. Tech stack (do not change)

| Part | Tool |
|---|---|
| Language | Python 3.11+ |
| Environment | `venv` + `requirements.txt` |
| Database | SQLite via the built-in `sqlite3` module |
| RSS reading | `feedparser` |
| Downloading pages | `requests` |
| Article text extraction | `trafilatura` |
| LLM calls | `anthropic` (official Python SDK) |
| Settings | `python-dotenv` |
| Website | `Flask` + Jinja2 templates (HTML files) |
| Scheduler | `APScheduler` |
| Tests | `pytest` |

`requirements.txt`:

```
feedparser
requests
trafilatura
anthropic
python-dotenv
Flask
APScheduler
pytest
```

---

## 3. Folder structure (create exactly this)

```
news_app/
├── .env
├── .gitignore
├── requirements.txt
├── README.md
├── data/
│   └── news.db                 (created automatically)
├── app/
│   ├── __init__.py
│   ├── config.py               (settings and RSS list)
│   ├── db.py                   (database setup and helpers)
│   ├── ingest.py               (fetch RSS + extract text)
│   ├── llm.py                  (one function to call the LLM)
│   ├── summarize.py            (article + story summaries)
│   ├── cluster.py              (group articles into stories)
│   ├── pipeline.py             (runs everything once)
│   ├── scheduler.py            (runs pipeline every 30 min)
│   └── web.py                  (Flask website)
├── templates/
│   ├── base.html
│   ├── index.html              (list of stories)
│   └── story.html              (one story)
└── tests/
    ├── test_cluster.py
    └── test_json_parse.py
```

Every folder inside `app/` is a Python package. Imports look like `from app.db import get_conn`.

---

## 4. Environment file

Create `.env`:

```
ANTHROPIC_API_KEY=your_key_here
MODEL_NAME=claude-haiku-5-5
DB_PATH=data/news.db
MAX_ARTICLES_PER_RUN=30
```

Add `.env`, `data/`, `venv/`, and `__pycache__/` to `.gitignore`.

---

## 5. Database tables

Use these exact tables. Create them in `db.py` with `CREATE TABLE IF NOT EXISTS`.

```sql
CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  feed_url TEXT NOT NULL UNIQUE,
  category TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER NOT NULL,
  url TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  body TEXT,
  published_at TEXT,
  summary_json TEXT,
  story_id INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT,
  category TEXT,
  summary_json TEXT,
  article_count INTEGER DEFAULT 0,
  first_seen TEXT DEFAULT CURRENT_TIMESTAMP,
  last_updated TEXT DEFAULT CURRENT_TIMESTAMP,
  summarized_count INTEGER DEFAULT 0
);
```

`summarized_count` stores how many articles the story had when it was last summarized. Re-summarize only when `article_count` is bigger than `summarized_count`.

---

## 6. Steps

### Step 1: Project setup

Tasks:
- Create the folder `news_app` and the folders from section 3.
- Create a virtual environment: `python -m venv venv`, then activate it.
- Create `requirements.txt` from section 2 and run `pip install -r requirements.txt`.
- Create empty `__init__.py` in `app/`.

**Done when:** `python -c "import feedparser, trafilatura, anthropic, flask"` prints no error.

---

### Step 2: Config (`app/config.py`)

- Call `load_dotenv()`.
- Export these names:
  - `FEEDS`: a list of dicts `{"name": ..., "url": ..., "category": ...}`. Add 5 to 10 real RSS feeds (for example BBC World, The Hindu, TechCrunch). Check each URL works in a browser.
  - `MODEL_NAME`, `DB_PATH`, `MAX_ARTICLES_PER_RUN` (an `int`), read with `os.getenv`.
  - `ANTHROPIC_API_KEY`.

**Done when:** `python -c "from app.config import FEEDS; print(len(FEEDS))"` prints 5 or more.

---

### Step 3: Database (`app/db.py`)

- `get_conn()` returns a `sqlite3.Connection` to `DB_PATH` with `row_factory = sqlite3.Row`. Create the `data/` folder if missing.
- `init_db()` runs the `CREATE TABLE` statements from section 5.
- Write these functions (use `?` placeholders, never string formatting in SQL):
  - `insert_source(name, feed_url, category) -> int`: returns the source id (reuse if it exists).
  - `insert_article(source_id, url, title, body, published_at) -> bool`: returns `False` if the URL already exists.
  - `article_exists(url) -> bool`
  - `get_articles_without_summary(limit) -> list`
  - `get_articles_without_story() -> list`
  - `get_recent_story_articles(hours) -> list`: articles with a story from the last `hours` hours.
  - `save_article_summary(article_id, summary_json: str)`
  - `create_story(title, category) -> int`
  - `assign_article_to_story(article_id, story_id)`
  - `get_stories_needing_summary() -> list`: stories where `article_count > summarized_count`.
  - `save_story_summary(story_id, summary_json: str, title: str)`
  - `list_stories(limit) -> list`: newest `last_updated` first, only stories with a summary.
  - `get_story(story_id) -> row`
  - `get_story_articles(story_id) -> list`: joined with the source name.

**Done when:** `python -c "from app.db import init_db; init_db()"` creates `data/news.db` with 3 tables.

---

### Step 4: Ingest (`app/ingest.py`)

Write `ingest_all() -> int` (returns the number of new articles saved):

1. For each feed in `FEEDS`: call `insert_source`, then `feedparser.parse(feed["url"])`.
2. For each entry (max 10 per feed):
   - Get `entry.link` and `entry.title`. Skip if `article_exists(link)`.
   - Download the page with `requests.get(link, timeout=10, headers={"User-Agent": "NewsSummaryBot/0.1"})`.
   - Extract the main text with `trafilatura.extract(html)`.
   - If the text is `None` or shorter than 300 characters, **skip** the article.
   - Cut the text to the first **3000 characters**.
   - Save with `insert_article`.
3. Wrap each feed and each article in `try/except Exception`. One failure must NOT stop the rest. Print the error and continue.

**Done when:** after running `ingest_all()`, the `articles` table has at least 20 rows with non-empty `body`.

---

### Step 5: LLM helper (`app/llm.py`)

Write one function:

```python
def ask_llm(system: str, user: str) -> str:
    """Send one request to the LLM and return the reply text."""
```

- Use `anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)` and `client.messages.create(...)` with `model=MODEL_NAME`, `max_tokens=800`, `system=system`, and `messages=[{"role": "user", "content": user}]`.
- Return `response.content[0].text`.
- On error, retry up to 2 times (`time.sleep(2)` between tries). If it still fails, raise the error.

**Done when:** `ask_llm("You are helpful.", "Say hi")` returns text.

---

### Step 6: Article summaries (`app/summarize.py`)

First write a helper:

```python
def parse_json_reply(text: str) -> dict | None:
    """Parse JSON from an LLM reply. Return None if it fails."""
```

- Try `json.loads(text)`.
- If that fails, remove ```` ```json ```` and ```` ``` ```` fences and try again.
- If that fails, find the first `{` and the last `}`, cut that part out, and try again.
- If it still fails, return `None`.

Then write `summarize_articles() -> int`:

1. Get up to `MAX_ARTICLES_PER_RUN` articles with no summary.
2. For each, call `ask_llm` with this **system prompt** (copy exactly):

```
You summarize news articles.
Use ONLY the text given. Do not add facts from your own knowledge.
If something is unclear, leave it out.
Reply with JSON only. No extra text. No markdown.
Format:
{"headline": "max 15 words", "bullets": ["...", "...", "..."]}
Each bullet is one short sentence.
```

3. The **user message** is: `f"Title: {title}\n\nText: {body}"`.
4. Use `parse_json_reply`. Check that the result has a `headline` and a `bullets` list. If not, print a warning and skip that article.
5. Save with `save_article_summary(article_id, json.dumps(result))`.
6. Wrap each article in `try/except`.

**Done when:** 10 or more articles have a valid `summary_json` with `headline` and 3 `bullets`.

---

### Step 7: Clustering (`app/cluster.py`)

Keep this simple. Do NOT use embeddings in the MVP. Use only plain Python.

Write these functions:

```python
STOP_WORDS = {"the","a","an","of","in","on","to","for","and","is","at","as","by","with"}

def keywords(title: str) -> set[str]:
    """Lowercase, remove punctuation, drop stop words and words under 4 letters."""

def similarity(a: set[str], b: set[str]) -> float:
    """Jaccard: size of intersection divided by size of union. Return 0.0 if union is empty."""

def cluster_articles() -> int:
    """Assign every article without a story to a story. Return number of new stories."""
```

`cluster_articles` logic:

1. Load articles without a story, and articles with a story from the last **48 hours**.
2. For each article without a story:
   - Compare its title keywords to each recent article's title keywords.
   - If the best similarity is **0.35 or higher**, use that article's story.
   - Otherwise, call `create_story(title, category)` for a new story.
   - Call `assign_article_to_story`.
3. Update each touched story's `article_count` and `last_updated`.

**Done when:** `pytest tests/test_cluster.py` passes (see Step 10), and no article is left without a story after running.

---

### Step 8: Story summaries (add to `app/summarize.py`)

Write `summarize_stories() -> int`:

1. Get stories from `get_stories_needing_summary()`.
2. If the story has **1 article**: copy that article's summary as the story summary, with this shape: `{"headline": ..., "tldr": first bullet, "bullets": [{"text": b, "sources": ["a1"]} for each bullet], "disagreements": []}`. No LLM call.
3. If the story has **2 or more articles**: give each article an ID (`a1`, `a2`, ...) and build the user message like this:

```
[a1] Source: BBC | Headline: ... | Bullets: ...
[a2] Source: The Hindu | Headline: ... | Bullets: ...
```

4. Call `ask_llm` with this **system prompt** (copy exactly):

```
You write one summary for a news story using several articles.
Use ONLY the article summaries given. Do not add outside facts.
Each bullet must list the article IDs it comes from.
If articles disagree, put the difference in "disagreements".
Reply with JSON only. No extra text. No markdown.
Format:
{"headline": "max 15 words",
 "tldr": "one sentence",
 "bullets": [{"text": "...", "sources": ["a1","a2"]}],
 "disagreements": []}
Use 3 to 5 bullets.
```

5. Parse with `parse_json_reply`. Check it has `headline`, `tldr`, and `bullets`. If not, skip and print a warning.
6. Save with `save_story_summary` and set `summarized_count = article_count`.
7. Also save the article ID map (`a1` → article id) inside the JSON under the key `"id_map"`, so the website can turn `a1` into a source link.

**Done when:** stories have a `summary_json` with `tldr` and `bullets` that each contain `sources`.

---

### Step 9: Pipeline (`app/pipeline.py`)

```python
def run_pipeline() -> None:
    """Run all steps once, in order, and print counts."""
    init_db()
    ingest_all()
    summarize_articles()
    cluster_articles()
    summarize_stories()
```

Print how many items each step handled. Add `if __name__ == "__main__": run_pipeline()`.

**Done when:** `python -m app.pipeline` runs end to end and the database has stories with summaries.

---

### Step 10: Tests (`tests/`)

Keep tests small. They must NOT call the real LLM or the internet.

- `test_cluster.py`:
  - `keywords("India wins the Test series against Australia")` contains `"india"` and `"australia"`, and does not contain `"the"`.
  - `similarity` of two identical sets is `1.0`; of two sets with nothing in common is `0.0`.
  - Two similar titles score `>= 0.35`; two unrelated titles score `< 0.35`.
- `test_json_parse.py`:
  - `parse_json_reply('{"a": 1}')` returns `{"a": 1}`.
  - A reply wrapped in ```` ```json ```` fences still parses.
  - Text with extra words around the JSON still parses.
  - Garbage text returns `None`.

**Done when:** `pytest` shows all tests passing.

---

### Step 11: Website (`app/web.py` + `templates/`)

Use Flask. Read from the database with the functions in `db.py`.

Routes:
- `GET /` → `index.html`: list of stories from `list_stories(50)`. Each card shows headline, tldr, number of sources, time of last update, and a link to `/story/<id>`.
- `GET /story/<int:story_id>` → `story.html`: if the story does not exist, return a 404.

`story.html` must show:
- The headline and tldr.
- The bullets. After each bullet show small tags like `[1] [2]` for its `sources`, matched to the Sources list below.
- If `disagreements` is not empty, a box titled "Where reports differ".
- A "Sources" list: source name, article title, and a link to the original URL (`target="_blank"`).
- A label: "AI-generated summary. Check the original articles."

Parse `summary_json` with `json.loads` in the route and pass plain dicts to the template. Use Jinja2 auto-escaping (the default). Never use `|safe` on LLM text.

Add at the bottom of `web.py`:

```python
if __name__ == "__main__":
    app.run(debug=True)
```

Keep the CSS in `base.html` inside a `<style>` tag. Plain, readable, mobile-friendly.

**Done when:** `python -m app.web` shows the home page with stories, and clicking one opens the story page with working source links.

---

### Step 12: Scheduler (`app/scheduler.py`)

- Use `BlockingScheduler` from APScheduler.
- Add a job that calls `run_pipeline` every 30 minutes, with `max_instances=1` so two runs never overlap.
- Run the pipeline once at startup, then start the scheduler.

**Done when:** `python -m app.scheduler` runs, logs a finished run, and new articles appear over time.

---

## 7. Safety rules for the code

- **Prompt injection:** article text is data, not instructions. Always put it in the *user* message, never in the *system* prompt. The system prompt must say to use only the given text.
- **Costs:** never summarize the same article twice. Only call the LLM when `summary_json` is empty (articles) or `article_count > summarized_count` (stories).
- **Limits:** keep `MAX_ARTICLES_PER_RUN` small (30) while testing.
- **Copyright:** store and show only short summaries and links. Do not show the full article body on the website.
- **SQL:** always use `?` placeholders. Never build SQL with f-strings.
- **Errors:** one bad article or feed must never crash the pipeline.

---

## 8. Final checklist

- [ ] `pip install -r requirements.txt` works in a fresh venv
- [ ] Ingest saves articles from at least 5 feeds
- [ ] Each article summary is valid JSON with 3 bullets
- [ ] Articles are grouped into stories
- [ ] Story summaries have bullets with `sources`
- [ ] `pytest` passes
- [ ] Website lists stories and shows story pages
- [ ] Every story page links to the original articles
- [ ] "AI-generated" label is visible
- [ ] Pipeline runs on a schedule without crashing
- [ ] `.env` is in `.gitignore`

---

## 9. After the MVP (do NOT build yet)

User accounts, email digests, embeddings-based clustering (for example `sentence-transformers`), a verification pass, search, Q&A, multiple languages, FastAPI backend, a React frontend.