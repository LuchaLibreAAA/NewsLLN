import os
from unittest.mock import patch

import app.config as cfg


def test_env_int_fallback_and_minimum() -> None:
    """Verify _env_int handles blanks, invalid text, and lower bounds."""
    with patch.dict(os.environ, {"WIRELINE_TEST_INT": ""}, clear=False):
        assert cfg._env_int("WIRELINE_TEST_INT", 30, minimum=1) == 30
    with patch.dict(os.environ, {"WIRELINE_TEST_INT": "abc"}, clear=False):
        assert cfg._env_int("WIRELINE_TEST_INT", 30, minimum=1) == 30
    with patch.dict(os.environ, {"WIRELINE_TEST_INT": "-5"}, clear=False):
        assert cfg._env_int("WIRELINE_TEST_INT", 30, minimum=1) == 1
    with patch.dict(os.environ, {"WIRELINE_TEST_INT": "45"}, clear=False):
        assert cfg._env_int("WIRELINE_TEST_INT", 30, minimum=1) == 45
