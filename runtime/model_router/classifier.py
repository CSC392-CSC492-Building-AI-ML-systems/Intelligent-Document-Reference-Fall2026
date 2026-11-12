"""Complexity classification with TypeSafe Jev (or any server speaking its /v1/systemone format)."""

import time
from typing import Any, Protocol

import httpx2
from typesafe_sdk import Choice, Noul, RetryPolicy, Score, TypeSafeClient

from model_router.config import Settings
from model_router.schemas import RouteSignals

TASK_TYPES: dict[str, str] = {
    "tag_event": "Label or describe a single terminal event or command.",
    "summarize": "Summarize or explain part of a terminal session.",
    "generate_artifact": "Produce a runnable artifact: Dockerfile, script, config, or a post-mortem.",
    "qa": "Answer a question about past sessions or documents.",
    "other": "Anything else.",
}

QUESTIONS = {
    "complexity": Score(
        instructions="How much model capability does this request need to be answered well?",
        criteria=[
            "Trivial: tag, label or explain one command or one event, e.g. what a flag means or whether a command failed.",
            "Moderate: summarize or answer a question about a few events from one session.",
            "Demanding: write a Dockerfile, script, CI workflow or incident post-mortem; diagnose a multi-step failure "
            "and propose fixes; or compare, merge or trace changes across several sessions.",
        ],
    ),
    "task_type": Choice(instructions="What kind of task is this?", criteria=TASK_TYPES),
    "sensitive": Noul(
        instructions="Does this text contain a secret or private detail?",
        criteria={
            "true": "It contains a password, API key, token or credential, a private key, an IP address or internal "
                    "hostname (such as *.internal or *.corp), a named customer or company tied to their systems, "
                    "or personal information.",
            "false": "It contains only generic commands, code and questions, with no secrets or private details.",
        },
    ),
}


class Classifier(Protocol):
    def classify(self, messages: list[dict[str, Any]]) -> RouteSignals: ...


def conversation_text(messages: list[dict[str, Any]], max_chars: int) -> str:
    """Flatten messages to text, keeping the most recent `max_chars` characters."""
    lines = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
        lines.append(f"{message.get('role', 'user')}: {content or ''}")
    return "\n".join(lines)[-max_chars:]


def _jev_confidence(result: Any, name: str, default: float) -> float:
    """Jev-equivalent confidence. Laya's own `confidence` is normalized entropy and sends the
    Jev-formula value as `x_jev_confidence`; prefer that so thresholds mean the same on both."""
    try:
        value = result.raw_http_response.json()["answers"][name].get("x_jev_confidence")
    except Exception:
        return default
    return float(value) if isinstance(value, (int, float)) else default


class JevClassifier:
    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None) -> None:
        self._max_chars = settings.jev_max_chars
        self._client = TypeSafeClient(
            api_key=settings.jev_api_key.get_secret_value(),
            base_url=settings.jev_base_url,
            model=settings.jev_model,
            timeout=settings.jev_timeout_s,
            # Routing must stay fast; a failed call falls back to local instead of retrying.
            retry=RetryPolicy(max_retries=0),
            compression=None if settings.jev_compression else False,
            transport=transport,
        )

    def classify(self, messages: list[dict[str, Any]]) -> RouteSignals:
        start = time.perf_counter()
        result = self._client.system_one(
            state=conversation_text(messages, self._max_chars), questions=QUESTIONS
        )
        complexity = result.scores["complexity"]
        task_type = result.choices["task_type"]
        return RouteSignals(
            complexity=complexity.score,
            complexity_confidence=_jev_confidence(result, "complexity", complexity.confidence),
            complexity_probabilities=dict(complexity.probabilities),
            task_type=task_type.choice,
            task_type_confidence=_jev_confidence(result, "task_type", task_type.confidence),
            sensitive=result.nouls["sensitive"].noul,
            classifier_model=result.model,
            latency_ms=(time.perf_counter() - start) * 1000,
        )

    def close(self) -> None:
        self._client.close()
