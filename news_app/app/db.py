import os
import sqlite3

from app.config import DB_PATH


def get_conn() -> sqlite3.Connection:
    """Return a SQLite connection with Row factory enabled."""
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create the database tables if they do not exist."""
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sources (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT NOT NULL,
                  feed_url TEXT NOT NULL UNIQUE,
                  category TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS articles (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  source_id INTEGER NOT NULL,
                  url TEXT NOT NULL UNIQUE,
                  title TEXT NOT NULL,
                  body TEXT,
                  published_at TEXT,
                  image_url TEXT,
                  summary_json TEXT,
                  story_id INTEGER,
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(articles)").fetchall()
            }
            if "image_url" not in cols:
                conn.execute("ALTER TABLE articles ADD COLUMN image_url TEXT")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stories (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  title TEXT,
                  category TEXT,
                  summary_json TEXT,
                  article_count INTEGER DEFAULT 0,
                  first_seen TEXT DEFAULT CURRENT_TIMESTAMP,
                  last_updated TEXT DEFAULT CURRENT_TIMESTAMP,
                  summarized_count INTEGER DEFAULT 0
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_articles_story_id ON articles(story_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_stories_category ON stories(category)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_stories_last_updated ON stories(last_updated DESC)"
            )
    finally:
        conn.close()


def insert_source(name: str, feed_url: str, category: str) -> int:
    """Insert a source or return its existing id."""
    conn = get_conn()
    try:
        with conn:
            row = conn.execute(
                "SELECT id FROM sources WHERE feed_url = ?",
                (feed_url,),
            ).fetchone()
            if row is not None:
                return int(row["id"])
            cur = conn.execute(
                "INSERT INTO sources (name, feed_url, category) VALUES (?, ?, ?)",
                (name, feed_url, category),
            )
            return int(cur.lastrowid)
    finally:
        conn.close()


def article_exists(url: str) -> bool:
    """Return True if an article with the given URL exists."""
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT 1 FROM articles WHERE url = ?",
            (url,),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def insert_article(
    source_id: int,
    url: str,
    title: str,
    body: str,
    published_at: str | None,
    image_url: str | None = None,
) -> bool:
    """Insert an article and return False if its URL already exists."""
    conn = get_conn()
    try:
        with conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO articles (source_id, url, title, body, published_at, image_url)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (source_id, url, title, body, published_at, image_url),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


def update_article_image(article_id: int, image_url: str) -> None:
    """Store an extracted image URL for an existing article."""
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                "UPDATE articles SET image_url = ? WHERE id = ?",
                (image_url, article_id),
            )
    finally:
        conn.close()


def get_articles_without_summary(limit: int) -> list[sqlite3.Row]:
    """Return up to limit articles that have no summary_json."""
    safe_limit = max(0, int(limit))
    conn = get_conn()
    try:
        return conn.execute(
            """
            SELECT * FROM articles
            WHERE summary_json IS NULL
            ORDER BY id ASC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()


def get_articles_without_story() -> list[sqlite3.Row]:
    """Return articles not yet assigned to a story, including source category."""
    conn = get_conn()
    try:
        return conn.execute(
            """
            SELECT a.*, s.category AS category
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE a.story_id IS NULL
            ORDER BY a.id ASC
            """
        ).fetchall()
    finally:
        conn.close()


def get_recent_story_articles(hours: int) -> list[sqlite3.Row]:
    """Return articles assigned to a story within the last hours hours."""
    safe_hours = max(0, int(hours))
    conn = get_conn()
    try:
        offset = f"-{safe_hours} hours"
        return conn.execute(
            """
            SELECT * FROM articles
            WHERE story_id IS NOT NULL
              AND created_at >= datetime('now', ?)
            ORDER BY id DESC
            """,
            (offset,),
        ).fetchall()
    finally:
        conn.close()


def save_article_summary(article_id: int, summary_json: str) -> None:
    """Save the JSON summary for an article."""
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                "UPDATE articles SET summary_json = ? WHERE id = ?",
                (summary_json, article_id),
            )
    finally:
        conn.close()


def create_story(title: str, category: str) -> int:
    """Create a new story row and return its id."""
    conn = get_conn()
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO stories (title, category) VALUES (?, ?)",
                (title, category),
            )
            return int(cur.lastrowid)
    finally:
        conn.close()


def assign_article_to_story(article_id: int, story_id: int) -> None:
    """Assign an article to a story and update the story counts and timestamp."""
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                "UPDATE articles SET story_id = ? WHERE id = ?",
                (story_id, article_id),
            )
            conn.execute(
                """
                UPDATE stories
                SET article_count = (SELECT COUNT(*) FROM articles WHERE story_id = ?),
                    last_updated = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (story_id, story_id),
            )
    finally:
        conn.close()


def get_stories_needing_summary() -> list[sqlite3.Row]:
    """Return stories whose article_count exceeds summarized_count."""
    conn = get_conn()
    try:
        return conn.execute(
            """
            SELECT * FROM stories
            WHERE article_count > summarized_count
            ORDER BY id ASC
            """
        ).fetchall()
    finally:
        conn.close()


def save_story_summary(story_id: int, summary_json: str, title: str) -> None:
    """Save a story summary and mark summarized_count equal to article_count."""
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                """
                UPDATE stories
                SET summary_json = ?,
                    title = ?,
                    summarized_count = article_count,
                    last_updated = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (summary_json, title, story_id),
            )
    finally:
        conn.close()


def _story_where_clause(category: str = "", query: str = "") -> tuple[str, list[str]]:
    """Build parameterized WHERE clause and bind values for summarized story queries."""
    clauses = ["summary_json IS NOT NULL", "summary_json != ''"]
    params: list[str] = []
    if category:
        clauses.append("LOWER(COALESCE(category, '')) = LOWER(?)")
        params.append(category.strip())
    if query:
        pattern = f"%{query.strip().lower()}%"
        clauses.append(
            """(
                LOWER(COALESCE(title, '')) LIKE ?
                OR LOWER(COALESCE(summary_json, '')) LIKE ?
                OR EXISTS (
                    SELECT 1 FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE a.story_id = stories.id
                      AND (LOWER(s.name) LIKE ? OR LOWER(a.title) LIKE ?)
                )
            )"""
        )
        params.extend([pattern, pattern, pattern, pattern])
    return " AND ".join(clauses), params


def count_articles() -> int:
    """Return total count of ingested articles."""
    conn = get_conn()
    try:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM articles").fetchone()
        return int(row["cnt"]) if row is not None else 0
    finally:
        conn.close()


def list_categories() -> list[str]:
    """Return distinct non-empty categories for summarized stories."""
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT category FROM stories
            WHERE summary_json IS NOT NULL AND summary_json != ''
              AND category IS NOT NULL AND category != ''
            ORDER BY category ASC
            """
        ).fetchall()
        return [str(r["category"]) for r in rows]
    finally:
        conn.close()


def count_summarized_stories(category: str = "", query: str = "") -> int:
    """Return total count of summarized stories matching optional filters."""
    where_sql, params = _story_where_clause(category, query)
    conn = get_conn()
    try:
        row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM stories WHERE {where_sql}",
            tuple(params),
        ).fetchone()
        return int(row["cnt"]) if row is not None else 0
    finally:
        conn.close()


_STORY_IMAGE_SUBQUERY = """(
    SELECT a.image_url
    FROM articles a
    WHERE a.story_id = stories.id
      AND (a.image_url LIKE 'https://%' OR a.image_url LIKE 'http://%')
    ORDER BY a.id ASC
    LIMIT 1
)"""


def list_stories(
    limit: int,
    offset: int = 0,
    category: str = "",
    query: str = "",
    photos_first: bool = True,
) -> list[sqlite3.Row]:
    """Return summarized stories, prioritizing stories with images by default."""
    where_sql, params = _story_where_clause(category, query)
    order_sql = (
        """
        CASE
          WHEN image_url LIKE 'https://%' OR image_url LIKE 'http://%' THEN 0
          ELSE 1
        END ASC,
        last_updated DESC,
        id DESC
        """
        if photos_first
        else "last_updated DESC, id DESC"
    )
    safe_limit = max(0, int(limit))
    safe_offset = max(0, int(offset))
    conn = get_conn()
    try:
        return conn.execute(
            f"""
            SELECT stories.*,
                   {_STORY_IMAGE_SUBQUERY} AS image_url
            FROM stories
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            (*params, safe_limit, safe_offset),
        ).fetchall()
    finally:
        conn.close()


def get_story(story_id: int) -> sqlite3.Row | None:
    """Return a single story row by id, or None if missing."""
    conn = get_conn()
    try:
        return conn.execute(
            f"""
            SELECT stories.*,
                   {_STORY_IMAGE_SUBQUERY} AS image_url
            FROM stories
            WHERE id = ?
            """,
            (story_id,),
        ).fetchone()
    finally:
        conn.close()


def get_story_articles(story_id: int) -> list[sqlite3.Row]:
    """Return all articles for a story joined with their source name."""
    conn = get_conn()
    try:
        return conn.execute(
            """
            SELECT a.*, s.name AS source_name
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE a.story_id = ?
            ORDER BY a.id ASC
            """,
            (story_id,),
        ).fetchall()
    finally:
        conn.close()
