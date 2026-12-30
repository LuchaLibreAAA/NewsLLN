import os
from typing import Any

from dotenv import load_dotenv

load_dotenv()

def _env_int(name: str, default: int, minimum: int = 0) -> int:
    """Parse an integer env var with fallback default and lower bound."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


NEWSAPI_KEY: str = os.getenv("NEWSAPI_KEY", "").strip()
NEWSAPI_BASE_URL: str = os.getenv("NEWSAPI_BASE_URL", "https://newsapi.org/v2").strip().rstrip("/")
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_CHAT_API_KEY: str = os.getenv("GEMINI_CHAT_API_KEY", "").strip()
MODEL_NAME: str = os.getenv("MODEL_NAME", "gemini-3.5-flash-lite")
DB_PATH: str = os.getenv("DB_PATH", "data/news.db")
MAX_ARTICLES_PER_RUN: int = _env_int("MAX_ARTICLES_PER_RUN", 30, minimum=1)
REDIS_URL: str = os.getenv("REDIS_URL", "").strip()
REDIS_TTL_SECONDS: int = _env_int("REDIS_TTL_SECONDS", 1800, minimum=0)

NEWSAPI_TOPICS: list[dict[str, Any]] = [
    {
        "name": "Global Headlines",
        "category": "World",
        "endpoint": "top-headlines",
        "params": {"category": "general", "language": "en", "pageSize": 10},
    },
    {
        "name": "India News",
        "category": "India",
        "endpoint": "everything",
        "params": {"q": "India", "language": "en", "sortBy": "publishedAt", "pageSize": 10},
    },
    {
        "name": "Technology",
        "category": "Tech",
        "endpoint": "top-headlines",
        "params": {"category": "technology", "language": "en", "pageSize": 10},
    },
    {
        "name": "Business",
        "category": "Business",
        "endpoint": "top-headlines",
        "params": {"category": "business", "language": "en", "pageSize": 10},
    },
    {
        "name": "Sports",
        "category": "Sports",
        "endpoint": "top-headlines",
        "params": {"category": "sports", "language": "en", "pageSize": 10},
    },
]
