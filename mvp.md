# LLM-Based News Summary App: Full Plan

## 1. Product definition

**Problem:** People face too many articles, repeated coverage of the same story, and little time. 
**Solution:** An app that collects news from many sources, groups articles about the same event, and gives a short, accurate, source-linked summary.

**Target users:** Busy readers who want a daily briefing, and people who want multiple perspectives on one story.

**Differentiators (pick 2-3):**
- Story-level summaries, where one summary covers 10 articles on the same event
- Every claim links back to its source (trust)
- Customizable length and tone (TL;DR, 5 bullets, detailed)
- Regional focus (e.g., India plus global) and multilingual support

## 2. Features by phase

**MVP**
- Fetch articles from a fixed list of sources
- Per-article summary (3 bullets plus a one-line headline)
- Category feeds (Tech, World, India, Business, Sports)
- Link to original article, with source name and timestamp
- Basic search
- Web app (responsive)

**V1**
- Story clustering (multi-source summaries)
- User accounts, topic and source preferences
- Daily digest by email or push
- Summary length toggle
- Save and bookmark
- "Why this summary?" view that shows source sentences

**V2**
- Bias and perspective comparison across outlets
- Q&A over a story ("What happened after X?")
- Multilingual summaries (Bengali, Hindi, English)
- Audio briefing (text-to-speech)
- Timeline view of how a story evolved
- Mobile app (React Native, to reuse your React skills)

## 3. System architecture

```
Sources (RSS / APIs / scrapers)
        ↓
 Ingestion workers (scheduled)
        ↓
 Raw article store → Cleaning & extraction
        ↓
 Dedup + Embedding + Clustering
        ↓
 LLM Summarization pipeline (queue-based)
        ↓
 Postgres (+ pgvector) ←→ Redis cache
        ↓
 REST/GraphQL API
        ↓
 Web (Next.js/React) · Mobile · Email digests
```

**Suggested stack** (matches JS/React strengths):
- **Frontend:** Next.js + React + TypeScript + Tailwind
- **Backend:** Node.js (TypeScript) with Fastify or Express (Python is also fine for the NLP workers)
- **DB:** PostgreSQL + pgvector (articles, embeddings, users in one place)
- **Queue/jobs:** BullMQ with Redis
- **Cache:** Redis
- **Auth:** NextAuth or Clerk/Supabase Auth
- **Hosting:** Vercel (frontend), Railway/Fly.io/Render (backend and workers), managed Postgres
- **LLM access:** Anthropic or another provider via API, behind your own thin abstraction layer so you can swap providers

## 4. Data ingestion

**Sources, in order of preference:**
1. **RSS/Atom feeds.** Easiest and most legitimate. Many outlets publish them.
2. **News APIs** (NewsAPI, GNews, Mediastack, etc.). Check each one's terms, limits, and whether the free tier allows production use.
3. **Direct publisher partnerships or licensed feeds.** Needed if you commercialize.
4. **Scraping.** Last resort. Respect robots.txt and terms of service.

**Ingestion logic:**
- Scheduler polls each feed every 10-15 minutes (staggered per source)
- Store: URL, title, source, published time, raw HTML or text snippet, language
- Extract the main article body with a library such as Readability/Mozilla or trafilatura
- Canonicalize URLs (strip tracking params) and hash for exact-duplicate detection
- Track per-source health: failure rate, latency, last successful fetch

## 5. Processing pipeline

1. **Clean:** remove boilerplate, ads, and "related" blocks. Detect language. Drop paywalled or too-short content.
2. **Dedup:** exact (URL/hash), then near-duplicate (SimHash or embedding similarity).
3. **Embed:** create an embedding of title plus lead paragraphs and store it in pgvector.
4. **Cluster into stories:** group articles by embedding similarity within a time window (e.g., 48 hours). Start with a simple threshold approach, then try HDBSCAN or incremental clustering. Each cluster becomes a **Story**.
5. **Classify:** category and tags (a cheap model or zero-shot classifier).
6. **Summarize:** per-article first, then a story-level summary built from per-article summaries or key extracted facts (a map-reduce pattern).
7. **Validate:** run automated checks (see section 7), then publish.
8. **Update:** when new articles join a story, re-summarize with a debounce so you don't pay on every addition.

## 6. LLM design

**Model tiering to control cost:**
- Small, cheap model: classification, per-article summaries, tagging
- Stronger model: multi-source story synthesis, Q&A, bias comparison

**Prompting principles:**
- Instruct the model to use *only* the provided text and to say when something is unclear or conflicting
- Require structured JSON output (headline, bullets, key entities, confidence, source references)
- Pass articles with IDs and require each bullet to cite the IDs it came from
- Include the article publish dates so the model handles "latest" correctly
- Version your prompts and store the version with each summary

**Example output schema:**
```json
{
  "headline": "...",
  "tldr": "...",
  "bullets": [{"text": "...", "sources": ["a12", "a15"]}],
  "disagreements": ["Outlet A reports X, Outlet B reports Y"],
  "entities": ["..."],
  "confidence": "high|medium|low"
}
```

**Long inputs:** truncate smartly (lead plus key paragraphs) or chunk and merge. Don't blindly feed 10 full articles.

**Caching:** cache by hash of (input text, prompt version, model). Never summarize the same content twice.

## 7. Quality, accuracy, and trust

This part decides whether the app is worth using.

- **Hallucination controls:** citation-required bullets, plus a verification pass in which a second model call checks whether each bullet is supported by the cited text
- **Numbers and names check:** programmatically confirm that figures, dates, and named entities in the summary appear in the sources
- **Conflicting reports:** surface disagreements instead of silently picking one version
- **Breaking news:** label "developing story" and show last-updated time
- **Opinion vs. news:** detect and label op-eds, and don't summarize them as facts
- **Sensitive topics:** conservative wording for violence, elections, health, and communal issues. Consider human review or a hold queue for high-risk categories.
- **Evaluation set:** hand-build 100-200 article/story examples with reference summaries. Measure:
  - Faithfulness (LLM-as-judge plus manual spot checks)
  - Coverage of key facts
  - Compression ratio and readability
  - Run it on every prompt or model change (regression tests)
- **User feedback:** thumbs up/down and "report an error" on every summary, feeding back into the eval set

## 8. Data model (core tables)

- `sources` (id, name, feed_url, country, language, reliability_notes, active)
- `articles` (id, source_id, url, canonical_url, title, body, published_at, language, content_hash, embedding)
- `stories` (id, title, category, first_seen, last_updated, status)
- `story_articles` (story_id, article_id)
- `summaries` (id, story_id/article_id, type, content_json, model, prompt_version, created_at, verified_status)
- `users` (id, email, prefs_json, created_at)
- `user_interactions` (user_id, story_id, action [view/save/like/dismiss], timestamp)
- `feedback` (id, summary_id, user_id, type, comment)

## 9. API design (examples)

- `GET /stories?category=&page=` ranked feed
- `GET /stories/:id` summary, sources, timeline
- `GET /search?q=`
- `POST /feedback`
- `GET/PUT /me/preferences`
- `POST /me/bookmarks`
- `POST /stories/:id/ask` (V2 Q&A, rate limited)

## 10. Frontend / UX

- **Home:** ranked story cards with headline, 2-line summary, number of sources, time
- **Story page:** TL;DR, expandable bullets, source list with links, "developing" badge, perspective differences
- **Controls:** length toggle, category tabs, dark mode, text size
- **Trust UI:** inline citation markers, "AI-generated summary" label, an obvious path to the original articles
- **Performance:** server-side rendering and caching for fast loads; skeletons for slow parts
- **Accessibility:** semantic HTML, keyboard navigation, screen reader support

## 11. Ranking and personalization

- **Baseline ranking:** recency × source count (story importance) × category weight
- **Personalization (V1+):** topic preferences, source blocks/boosts, read and skip history
- **Diversity guard:** avoid filter bubbles by always including top global stories
- Start rule-based and add ML only once you have real interaction data

## 12. Infrastructure, cost, and scaling

**Cost drivers:** LLM tokens (largest), then embeddings, hosting, and email/push.

**Cost controls:**
- Summarize only articles that survive dedup and filters
- Cluster first and do one synthesis per story
- Use small models wherever quality allows
- Cache aggressively and debounce story updates
- Set daily budget caps with alerts and circuit breakers
- Batch or off-peak processing for non-urgent work

**Do a back-of-envelope estimate early:** (articles per day) × (avg tokens in + out) × (price per token) × (passes per article).

**Reliability:** retries with backoff, dead-letter queues, a provider fallback, and health dashboards.

**Observability:** structured logs, job metrics, LLM latency and cost per summary, and error tracking (e.g., Sentry).

**Security:** secrets in environment vaults, rate limiting, input sanitization (including defense against **prompt injection from article text**, so treat article content as untrusted data and never let it act as instructions), CORS, HTTPS, and hashed credentials.

## 13. Legal, ethical, and policy

- **Copyright:** summaries must be transformative and short. Don't reproduce articles or long quotes, always link to the source, and consider only using headline plus your own summary. Check each source's terms, and get licensing if you monetize.
- **Attribution:** show the source name and link prominently
- **Transparency:** label content as AI-generated and state its limitations
- **Privacy:** if operating in or serving the EU/India, follow GDPR/DPDP-style principles (minimal data, consent, deletion on request)
- **Misinformation responsibility:** source reliability tiers, corrections process, no summaries from unvetted sources
- **Bias:** monitor source mix so the app doesn't skew political perspective, and document your approach

## 14. Testing strategy

- **Unit tests:** parsers, dedup, clustering logic
- **Integration tests:** ingestion → summary → API with mocked LLM
- **LLM evals:** the offline eval set from section 7 in CI
- **Load tests:** feed endpoints and queue throughput
- **E2E tests:** Playwright/Cypress for key flows
- **Manual review:** a daily random sample of 10-20 summaries during early launch

## 15. Roadmap

| Phase | Duration (solo, part-time) | Deliverable |
|---|---|---|
| 0. Research & setup | 1-2 weeks | Source list, cost estimate, repo, schema, eval set started |
| 1. Ingestion | 2 weeks | RSS fetchers, cleaning, storage, scheduler |
| 2. Per-article summaries | 2 weeks | LLM pipeline, structured output, caching, basic feed UI |
| 3. Clustering & story summaries | 3 weeks | Embeddings, clustering, multi-source synthesis, citations |
| 4. Quality layer | 2 weeks | Verification pass, eval harness, feedback buttons |
| 5. Accounts & personalization | 2-3 weeks | Auth, preferences, bookmarks, digest emails |
| 6. Beta launch | 2 weeks | Deploy, monitoring, 20-50 testers, iterate |
| 7. V2 features | ongoing | Q&A, multilingual, audio, mobile app |

Realistically, a solid MVP takes around 2-3 months part-time.

## 16. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Hallucinated or wrong summaries | Citations, verification pass, eval set, feedback loop |
| LLM cost blowup | Tiered models, caching, caps, clustering first |
| Legal/copyright issues | RSS and licensed APIs, short transformative summaries, links to sources |
| Poor clustering (merged or split stories) | Tune thresholds, add entity overlap, human spot-checks |
| Scraper breakage | Prefer RSS/APIs, source health monitoring |
| Prompt injection via articles | Treat content as data, sandbox instructions, output validation |
| Provider outage or price change | Abstraction layer, fallback model |
| Low retention | Daily digest, personalization, a clear trust angle |

## 17. Monetization (optional, later)

- Free tier with daily limits, plus a premium tier (unlimited Q&A, custom digests, audio, ad-free)
- Newsletter sponsorships (once you have an audience)
- B2B: briefings for teams (finance, policy, competitor monitoring)
- Avoid ad models early since they conflict with the trust positioning

## 18. Immediate next steps

1. Choose a niche for the MVP (e.g., Indian tech news or a global top-stories digest). A narrow start makes quality manageable.
2. Pick 15-30 RSS sources and verify their terms.
3. Build the ingestion script and store 1-2 weeks of articles.
4. Hand-write reference summaries for ~50 stories to create your first eval set.
5. Prototype the summarization prompt with the citation schema and measure faithfulness before building any UI.

If you want, I can go deeper on any piece next: the database schema in SQL, the clustering algorithm, the prompt templates, a cost calculator, or a project folder structure to start coding.