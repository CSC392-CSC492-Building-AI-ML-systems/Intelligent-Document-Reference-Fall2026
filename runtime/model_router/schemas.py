"""Shared data types for routing requests and decisions."""

from typing import Any, Literal

from pydantic import BaseModel, Field

Target = Literal["local", "cloud"]


class RouteRequest(BaseModel):
    """A chat request plus routing metadata."""

    messages: list[dict[str, Any]]
    # Caller-imposed restriction: never leave the machine, regardless of the flag or classifier.
    local_only: bool = False
    # What the calling pipeline stage is doing (tag_event, summarize, generate_artifact, qa, ...).
    # Declared by the caller, not inferred, because it scopes what cloud approval covers.
    task: str | None = None


class RouteSignals(BaseModel):
    """What Jev said about a request."""

    complexity: float  # expected score on the 0-2 rubric
    complexity_confidence: float
    complexity_probabilities: dict[int, float] = Field(default_factory=dict)
    task_type: str
    task_type_confidence: float
    sensitive: float  # probability the text holds secrets or private data
    classifier_model: str
    latency_ms: float


class Decision(BaseModel):
    target: Target
    rule: str  # machine-readable name of the policy rule that fired
    reason: str  # human-readable explanation


class RouteResult(BaseModel):
    """Outcome of serving a request."""

    response: dict[str, Any]
    decision: Decision
    served_by: Target
    model: str
    fallback: bool = False
