import hashlib
import json
import time
from typing import Any

import redis
from redis.exceptions import RedisError

import app.config as config

FEED_VERSION_KEY = "wireline:feed:version"
_COOLDOWN_SECONDS = 30.0

_cached_url: str = ""
_client: redis.Redis | None = None
_retry_after: float = 0.0


def reset_cache_state() -> None:
    """Reset the cached Redis client and backoff timer."""
    global _cached_url, _client, _retry_after
    _cached_url = ""
    _client = None
    _retry_after = 0.0


def _mark_unavailable() -> None:
    """Drop the current Redis client and pause reconnect attempts briefly."""
    global _client, _retry_after
    _client = None
    _retry_after = time.monotonic() + _COOLDOWN_SECONDS


def get_redis_client() -> redis.Redis | None:
    """Return a connected Redis client, or None if unconfigured or unreachable."""
    global _cached_url, _client, _retry_after
    url = config.REDIS_URL.strip()
    if not url:
        return None
    if _client is not None and _cached_url == url:
        return _client
    if _cached_url == url and time.monotonic() < _retry_after:
        return None

    try:
        client = redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        client.ping()
        _cached_url = url
        _client = client
        _retry_after = 0.0
        return client
    except (RedisError, OSError, ValueError):
        _cached_url = url
        _mark_unavailable()
        return None


def cache_status() -> str:
    """Return 'connected', 'unconfigured', or 'unavailable' for Redis."""
    if not config.REDIS_URL.strip():
        return "unconfigured"
    client = get_redis_client()
    if client is None:
        return "unavailable"
    try:
        client.ping()
        return "connected"
    except (RedisError, OSError):
        _mark_unavailable()
        return "unavailable"


def make_hash_key(prefix: str, *parts: str) -> str:
    """Build a deterministic SHA-256 Redis key under the wireline namespace."""
    joined = "\x1f".join(parts).encode("utf-8")
    digest = hashlib.sha256(joined).hexdigest()
    return f"wireline:{prefix}:{digest}"


def feed_page_key(
    version: int,
    limit: int,
    offset: int,
    category: str = "",
    query: str = "",
    sort_mode: str = "photos",
) -> str:
    """Return the versioned Redis key for a paginated feed response."""
    safe_version = max(0, int(version))
    safe_limit = max(0, int(limit))
    safe_offset = max(0, int(offset))
    if not category and not query and sort_mode == "photos":
        return f"wireline:feed:v{safe_version}:p:{safe_limit}:{safe_offset}"
    digest = hashlib.sha256(
        f"{category.lower()}\x1f{query.lower()}\x1f{sort_mode}".encode("utf-8")
    ).hexdigest()[:16]
    return f"wireline:feed:v{safe_version}:f:{digest}:p:{safe_limit}:{safe_offset}"


def feed_count_key(version: int, category: str = "", query: str = "") -> str:
    """Return the versioned Redis key for the total summarized story count."""
    safe_version = max(0, int(version))
    if not category and not query:
        return f"wireline:feed:v{safe_version}:count"
    digest = hashlib.sha256(f"{category.lower()}\x1f{query.lower()}".encode("utf-8")).hexdigest()[:16]
    return f"wireline:feed:v{safe_version}:f:{digest}:count"


def story_detail_key(version: int, story_id: int) -> str:
    """Return the versioned Redis key for a story briefing payload."""
    safe_version = max(0, int(version))
    return f"wireline:story:v{safe_version}:{story_id}"


def newsapi_query_key(endpoint: str, params: dict[str, Any]) -> str:
    """Return a deterministic Redis key for a NewsAPI endpoint + query params."""
    serialized = json.dumps(
        {k: v for k, v in sorted(params.items()) if k != "apiKey"},
        sort_keys=True,
    )
    return make_hash_key("newsapi", endpoint, serialized)


def search_cache_key(query: str) -> str:
    """Return a deterministic Redis key for a live NewsAPI search query."""
    return make_hash_key("search", query.strip().lower())


def get_feed_version() -> int:
    """Return the current feed cache version integer from Redis (default 0)."""
    client = get_redis_client()
    if client is None:
        return 0
    try:
        raw = client.get(FEED_VERSION_KEY)
        return max(0, int(raw)) if raw is not None else 0
    except (RedisError, OSError, ValueError):
        _mark_unavailable()
        return 0


def bump_feed_version() -> int:
    """Increment the feed cache version in Redis so stale pages expire."""
    client = get_redis_client()
    if client is None:
        return 1
    try:
        return max(1, int(client.incr(FEED_VERSION_KEY)))
    except (RedisError, OSError, ValueError):
        _mark_unavailable()
        return 1


def get_cached_json(key: str) -> Any | None:
    """Fetch and decode a JSON value from Redis, returning None on miss or error."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        raw = client.get(key)
    except (RedisError, OSError):
        _mark_unavailable()
        return None
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def set_cached_json(key: str, value: Any, ttl: int | None = None) -> bool:
    """Encode value as JSON and store it in Redis with a TTL."""
    client = get_redis_client()
    if client is None:
        return False
    seconds = config.REDIS_TTL_SECONDS if ttl is None else ttl
    try:
        payload = json.dumps(value)
        if seconds > 0:
            client.setex(key, seconds, payload)
        else:
            client.set(key, payload)
        return True
    except (RedisError, OSError, TypeError, ValueError):
        _mark_unavailable()
        return False


def get_cached_text(key: str) -> str | None:
    """Fetch a raw string value from Redis, returning None on miss or error."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        return client.get(key)
    except (RedisError, OSError):
        _mark_unavailable()
        return None


def set_cached_text(key: str, value: str, ttl: int | None = None) -> bool:
    """Store a raw string value in Redis with a TTL."""
    client = get_redis_client()
    if client is None:
        return False
    seconds = config.REDIS_TTL_SECONDS if ttl is None else ttl
    try:
        if seconds > 0:
            client.setex(key, seconds, value)
        else:
            client.set(key, value)
        return True
    except (RedisError, OSError):
        _mark_unavailable()
        return False
