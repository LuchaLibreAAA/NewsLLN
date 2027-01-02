from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import app.cache as cache
import app.config as config
import app.llm as llm


def test_ask_llm_rejects_missing_or_placeholder_key() -> None:
    """Verify ask_llm fails fast when Gemini API key is missing or placeholder."""
    orig_key = config.GEMINI_API_KEY
    orig_redis = config.REDIS_URL
    cache.reset_cache_state()
    try:
        config.REDIS_URL = ""
        config.GEMINI_API_KEY = ""
        with pytest.raises(ValueError, match="not configured"):
            llm.ask_llm("sys", "hello")

        with pytest.raises(ValueError, match="not configured"):
            llm.ask_llm("sys", "hello", api_key="  your_key_here  ")
    finally:
        config.GEMINI_API_KEY = orig_key
        config.REDIS_URL = orig_redis
        cache.reset_cache_state()


def test_ask_llm_retries_and_rejects_empty_response() -> None:
    """Verify ask_llm retries transient errors and rejects blank Gemini replies."""
    orig_key = config.GEMINI_API_KEY
    orig_redis = config.REDIS_URL
    cache.reset_cache_state()
    try:
        config.REDIS_URL = ""
        config.GEMINI_API_KEY = "real-test-key"

        flaky_client = MagicMock()
        flaky_client.models.generate_content.side_effect = [
            RuntimeError("rate limit"),
            SimpleNamespace(text="  recovered answer  "),
        ]
        with (
            patch.object(llm.genai, "Client", return_value=flaky_client),
            patch.object(llm.time, "sleep") as mock_sleep,
        ):
            assert llm.ask_llm("sys", "prompt") == "recovered answer"
            mock_sleep.assert_called_once_with(1)

        blank_client = MagicMock()
        blank_client.models.generate_content.return_value = SimpleNamespace(text="   ")
        with (
            patch.object(llm.genai, "Client", return_value=blank_client),
            patch.object(llm.time, "sleep") as mock_sleep,
        ):
            with pytest.raises(ValueError, match="Empty response"):
                llm.ask_llm("sys", "blank prompt")
            assert blank_client.models.generate_content.call_count == 3
            assert mock_sleep.call_count == 2

        non_str_client = MagicMock()
        non_str_client.models.generate_content.return_value = SimpleNamespace(text=12345)
        with (
            patch.object(llm.genai, "Client", return_value=non_str_client),
            patch.object(llm.time, "sleep"),
        ):
            with pytest.raises(ValueError, match="Empty response"):
                llm.ask_llm("sys", "non string prompt")
    finally:
        config.GEMINI_API_KEY = orig_key
        config.REDIS_URL = orig_redis
        cache.reset_cache_state()
