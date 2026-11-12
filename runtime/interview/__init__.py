"""Voice interviewer (epic KAN-10): ask the person why they did that, and keep the answer.

KAN-57 (this commit) ships the design and the synthetic fixtures only: `fixtures` validates
`data/samples/interview/` and maps a fixture entry onto a schema-v1 `explanation` record.

KAN-58 adds `steps`, `chains`, `questions`, `store` and the CLI beside it and will re-export them here.
Nothing in this package imports the router, Whisper, torch or the network at import time: the fixture
checks must run in any venv that has pytest. The names below are resolved lazily so that
`python -m interview.fixtures` does not import the package twice.

Design: `docs/KAN-10-voice-interviewer.md`.
"""

from typing import Any

__all__ = [
    "ALLOWED_CONSENT_TERMS",
    "SECRET_TAGS",
    "check_all",
    "load_mock_sessions",
    "load_transcript_fixtures",
    "to_explanation",
    "validate_consent_record",
    "validate_transcript",
]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from . import fixtures

        return getattr(fixtures, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
