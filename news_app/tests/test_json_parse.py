from app.summarize import parse_json_reply


def test_parse_plain_json() -> None:
    """Verify plain JSON object string parses cleanly."""
    assert parse_json_reply('{"a": 1}') == {"a": 1}


def test_parse_fenced_json() -> None:
    """Verify JSON wrapped in markdown json fences parses cleanly."""
    reply = '```json\n{"headline": "Test", "bullets": ["One", "Two", "Three"]}\n```'
    assert parse_json_reply(reply) == {
        "headline": "Test",
        "bullets": ["One", "Two", "Three"],
    }


def test_parse_json_with_surrounding_text() -> None:
    """Verify JSON with extra prose before and after still parses."""
    reply = 'Here is the summary:\n{"a": 1, "b": "ok"}\nHope this helps!'
    assert parse_json_reply(reply) == {"a": 1, "b": "ok"}


def test_parse_garbage_returns_none() -> None:
    """Verify non-JSON text returns None."""
    assert parse_json_reply("not json at all") is None
