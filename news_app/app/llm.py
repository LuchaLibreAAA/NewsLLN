import time

from google import genai
from google.genai import types

import app.config as config
from app.cache import get_cached_text, make_hash_key, set_cached_text

LLM_CACHE_TTL_SECONDS = 604800  # 7 days


def ask_llm(system: str, user: str, api_key: str | None = None) -> str:
    """Send one request to Gemini (with Redis caching) and return the reply text."""
    cache_key = make_hash_key("llm", config.MODEL_NAME, system, user)
    cached = get_cached_text(cache_key)
    if cached is not None:
        return cached

    selected_key = (config.GEMINI_API_KEY if api_key is None else api_key).strip()
    if not selected_key or selected_key == "your_key_here":
        raise ValueError("Gemini API key is not configured in .env")

    client = genai.Client(api_key=selected_key)
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=config.MODEL_NAME,
                contents=user,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    max_output_tokens=800,
                ),
            )
            raw_text = response.text
            text = raw_text.strip() if isinstance(raw_text, str) else ""
            if not text:
                raise ValueError("Empty response text from Gemini")
            set_cached_text(cache_key, text, ttl=LLM_CACHE_TTL_SECONDS)
            return text
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
    assert last_error is not None
    raise last_error
