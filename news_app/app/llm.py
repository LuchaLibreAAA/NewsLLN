import time

from google import genai
from google.genai import types

from app.config import GEMINI_API_KEY, MODEL_NAME


def ask_llm(system: str, user: str) -> str:
    """Send one request to Gemini and return the reply text."""
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your_key_here":
        raise ValueError("GEMINI_API_KEY is not configured in .env")
    client = genai.Client(api_key=GEMINI_API_KEY)
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=user,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    max_output_tokens=800,
                ),
            )
            if not response.text:
                raise ValueError("Empty response text from Gemini")
            return response.text
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2)
    assert last_error is not None
    raise last_error
