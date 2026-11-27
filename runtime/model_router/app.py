"""FastAPI service. Run with: uvicorn --factory model_router.app:create_app"""

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from model_router.backends import BackendError
from model_router.router import Router, build_router
from model_router.schemas import RouteRequest


class ChatCompletionRequest(BaseModel):
    """OpenAI chat-completions body. `model` is ignored (the router picks); extra fields pass through."""

    model_config = ConfigDict(extra="allow")

    messages: list[dict[str, Any]]
    model: str | None = None
    stream: bool = False
    local_only: bool = False
    require_cloud: bool = False
    task: str | None = None


class RouteBody(BaseModel):
    messages: list[dict[str, Any]]
    local_only: bool = False
    task: str | None = None


class PolicyUpdate(BaseModel):
    routing_enabled: bool | None = None
    cloud_allowed: bool | None = None
    cloud_tasks: str | None = None


def create_app(router: Router | None = None) -> FastAPI:
    router = router or build_router()
    app = FastAPI(title="AutoDocs model router")

    def policy_state() -> dict[str, Any]:
        s = router.settings
        return {
            "routing_enabled": s.routing_enabled,
            "cloud_allowed": s.cloud_allowed,
            "cloud_only": s.cloud_only,
            "cloud_tasks": s.cloud_tasks,
            "cloud_configured": router.cloud is not None,
            "jev_base_url": s.jev_base_url,
            "local_model": router.local.model,
            "cloud_model": router.cloud.model if router.cloud else None,
        }

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", **policy_state()}

    @app.get("/routing")
    def get_routing() -> dict[str, Any]:
        return policy_state()

    @app.put("/routing")
    def put_routing(update: PolicyUpdate) -> dict[str, Any]:
        try:
            router.set_policy(
                routing_enabled=update.routing_enabled,
                cloud_allowed=update.cloud_allowed,
                cloud_tasks=update.cloud_tasks,
            )
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return policy_state()

    @app.post("/route")
    def dry_run(body: RouteBody) -> dict[str, Any]:
        decision, signals, error = router.route(RouteRequest(messages=body.messages, local_only=body.local_only, task=body.task))
        return {
            "decision": decision.model_dump(),
            "signals": signals.model_dump() if signals else None,
            "classifier_error": error,
        }

    @app.post("/v1/chat/completions")
    def chat_completions(body: ChatCompletionRequest) -> JSONResponse:
        if body.stream:
            raise HTTPException(status_code=400, detail="Streaming is not supported yet.")
        if body.require_cloud and not router.settings.cloud_only:
            raise HTTPException(status_code=409, detail="Start the cloud-only router for this request.")
        params = body.model_extra or {}
        try:
            result = router.complete(RouteRequest(messages=body.messages, local_only=body.local_only, task=body.task), params)
        except BackendError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        return JSONResponse(
            result.response,
            headers={
                "x-route-target": result.served_by,
                "x-route-rule": result.decision.rule,
                "x-route-model": result.model,
                "x-route-fallback": str(result.fallback).lower(),
            },
        )

    return app
