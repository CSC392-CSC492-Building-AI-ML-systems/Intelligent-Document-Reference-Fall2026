"""AutoDocs local/cloud model router (KAN-9). Design: docs/KAN-9-llm-router.md."""

from model_router.config import Settings
from model_router.policy import decide, precheck
from model_router.router import Router, build_router
from model_router.schemas import Decision, RouteRequest, RouteResult, RouteSignals

__all__ = [
    "Decision",
    "RouteRequest",
    "RouteResult",
    "RouteSignals",
    "Router",
    "Settings",
    "build_router",
    "decide",
    "precheck",
]
