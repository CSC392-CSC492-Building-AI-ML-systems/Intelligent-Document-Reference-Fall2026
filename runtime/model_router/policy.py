"""Deterministic routing policy. Pure functions, no I/O.

Rules are checked in order and the first match wins. Every rule that can't be sure a
request is safe and worth sending out routes it local.
"""

from model_router.config import Settings
from model_router.schemas import Decision, RouteRequest, RouteSignals


def precheck(settings: Settings, request: RouteRequest) -> Decision | None:
    """Rules that need no classification. A non-None result means Jev is not called."""
    if not settings.routing_enabled:
        return Decision(target="local", rule="routing_disabled", reason="Routing flag is off.")
    if not settings.cloud_allowed:
        return Decision(target="local", rule="cloud_not_permitted", reason="Cloud policy is local-only.")
    if request.local_only:
        return Decision(target="local", rule="request_local_only", reason="Request is marked local-only.")
    if not settings.cloud_task_approved(request.task):
        return Decision(
            target="local",
            rule="task_not_approved",
            reason=f"Cloud approval does not cover task {request.task!r} (CLOUD_TASKS={settings.cloud_tasks}).",
        )
    return None


def decide(settings: Settings, request: RouteRequest, signals: RouteSignals | None) -> Decision:
    """Pick local or cloud. `signals` is None when the classifier failed."""
    early = precheck(settings, request)
    if early is not None:
        return early
    if signals is None:
        return Decision(target="local", rule="classifier_unavailable", reason="Classifier failed or timed out.")
    if signals.sensitive >= settings.sensitive_gate:
        return Decision(
            target="local",
            rule="sensitive",
            reason=f"Sensitive-data probability {signals.sensitive:.2f} >= {settings.sensitive_gate}.",
        )
    if signals.complexity_confidence < settings.confidence_floor:
        return Decision(
            target="cloud",
            rule="low_confidence",
            reason=f"Complexity confidence {signals.complexity_confidence:.2f} < {settings.confidence_floor}; escalating.",
        )
    if signals.complexity >= settings.complexity_threshold:
        return Decision(
            target="cloud",
            rule="complex",
            reason=f"Complexity {signals.complexity:.2f} >= {settings.complexity_threshold}.",
        )
    return Decision(
        target="local",
        rule="simple",
        reason=f"Complexity {signals.complexity:.2f} < {settings.complexity_threshold}.",
    )
