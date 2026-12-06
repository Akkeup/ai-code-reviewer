"""Package smoke tests."""

from ai_reviewer import __version__


def test_version_is_available() -> None:
    assert __version__ == "0.1.0"

