"""Orchestration: classify (if allowed), decide, serve, fall back, log."""

import logging
import time
import uuid
from typing import Any

from model_router import policy
from model_router.backends import BackendError, ChatBackend
from model_router.classifier import Classifier
from model_router.config import Settings
from model_router.log import DecisionLogger, prompt_hash
from model_router.scrub import Scrubber, scrub_messages
from model_router.schemas import Decision, RouteRequest, RouteResult, RouteSignals

logger = logging.getLogger(__name__)


class Router:
    def __init__(
        self,
        settings: Settings,
        local: ChatBackend,
        cloud: ChatBackend | None,
        classifier: Classifier | None,
        scrubber: Scrubber,
        decision_log: DecisionLogger,
    ) -> None:
        self.settings = settings
        self.local = local
        self.cloud = cloud
        self.classifier = classifier
        self.scrubber = scrubber
        self.decision_log = decision_log

    def set_policy(
        self, *, routing_enabled: bool | None = None, cloud_allowed: bool | None = None, cloud_tasks: str | None = None
    ) -> None:
        """Runtime toggle for the routing flag and cloud approval."""
        update: dict[str, bool | str] = {}
        if cloud_tasks is not None:
            update["cloud_tasks"] = cloud_tasks
        if routing_enabled is not None:
            update["routing_enabled"] = routing_enabled
        if cloud_allowed is not None:
            if cloud_allowed and self.cloud is None:
                raise ValueError("No cloud backend is configured (set CLOUD_BASE_URL and CLOUD_MODEL).")
            update["cloud_allowed"] = cloud_allowed
        self.settings = self.settings.model_copy(update=update)

    def route(self, request: RouteRequest) -> tuple[Decision, RouteSignals | None, str | None]:
        """Decide where a request goes without serving it. Returns (decision, signals, classifier_error)."""
        settings = self.settings
        early = policy.precheck(settings, request)
        if early is not None:
            return early, None, None
        if settings.cloud_only:
            return Decision(target="cloud", rule="cloud_only", reason="This router is configured for cloud-only inference."), None, None
        signals, error = None, None
        if self.classifier is None:
            error = "no classifier configured"
        else:
            messages = request.messages
            if settings.jev_is_remote:
                messages = scrub_messages(self.scrubber, messages)
            try:
                signals = self.classifier.classify(messages)
            except Exception as exc:  # any classifier failure must fail safe to local
                error = f"{type(exc).__name__}: {exc}"
                logger.warning("Jev classification failed: %s", error)
        return policy.decide(settings, request, signals), signals, error

    def complete(self, request: RouteRequest, params: dict[str, Any] | None = None) -> RouteResult:
        request_id = uuid.uuid4().hex
        start = time.perf_counter()
        decision, signals, classifier_error = self.route(request)
        served_by, fallback, backend_error = decision.target, False, None

        try:
            if self.settings.cloud_only:
                if decision.target != "cloud" or self.cloud is None:
                    served_by = "none"
                    raise BackendError("Cloud-only inference is unavailable for this request: " + decision.reason)
                key = self.settings.cloud_api_key
                if self.settings.cloud_base_url.rstrip("/") == "https://api.openai.com/v1" and not (
                    key and key.get_secret_value()
                ):
                    served_by = "none"
                    raise BackendError("Set CLOUD_API_KEY in the local .env and restart the router.")
            if decision.target == "cloud" and self.cloud is not None:
                try:
                    response = self.cloud.complete(scrub_messages(self.scrubber, request.messages), params)
                except BackendError as exc:
                    if self.settings.cloud_only:
                        raise
                    logger.warning("Cloud call failed, falling back to local: %s", exc)
                    backend_error, served_by, fallback = str(exc), "local", True
                    response = self.local.complete(request.messages, params)
            else:
                served_by = "local"
                response = self.local.complete(request.messages, params)
        except BackendError as exc:
            self._log(request_id, request, decision, signals, classifier_error, served_by, fallback, str(exc), start)
            raise

        self._log(request_id, request, decision, signals, classifier_error, served_by, fallback, backend_error, start)
        backend = self.cloud if served_by == "cloud" and self.cloud else self.local
        return RouteResult(response=response, decision=decision, served_by=served_by, model=backend.model, fallback=fallback)

    def _log(self, request_id, request, decision, signals, classifier_error, served_by, fallback, backend_error, start) -> None:
        self.decision_log.write(
            {
                "request_id": request_id,
                "prompt_sha256": prompt_hash(request.messages),
                "routing_enabled": self.settings.routing_enabled,
                "cloud_allowed": self.settings.cloud_allowed,
                "local_only": request.local_only,
                "task": request.task,
                "cloud_tasks": self.settings.cloud_tasks,
                "decision": decision.model_dump(),
                "signals": signals.model_dump() if signals else None,
                "classifier_error": classifier_error,
                "served_by": served_by,
                "fallback": fallback,
                "backend_error": backend_error,
                "total_ms": round((time.perf_counter() - start) * 1000, 1),
            }
        )


def build_router(settings: Settings | None = None) -> Router:
    """Wire up a Router from settings."""
    from model_router.classifier import JevClassifier
    from model_router.scrub import CaptureScrubber

    settings = settings or Settings()
    local = ChatBackend("local", settings.local_base_url, settings.local_model, settings.local_api_key, settings.local_timeout_s)
    cloud = (
        ChatBackend("cloud", settings.cloud_base_url, settings.cloud_model, settings.cloud_api_key, settings.cloud_timeout_s)
        if settings.cloud_configured
        else None
    )
    return Router(settings, local, cloud, JevClassifier(settings), CaptureScrubber(settings.scrub_terms), DecisionLogger(settings.decision_log_path))
