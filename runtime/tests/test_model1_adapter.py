"""KAN-55: Group 2's Model 1 tagging can call the model through the router unchanged."""

import httpx
from fastapi.testclient import TestClient

from conftest import FakeClassifier, make_router, make_settings, signals
from model_router.app import create_app
from model_router.client import RouterClient
from model_router.integrations.model1 import TAG_MAX_TOKENS, decoder_schema, router_complete, tagging_params

# Shaped like understanding/tagging's annotation schema: a nested uniqueItems the decoder rejects.
SCHEMA = {
    "type": "object",
    "required": ["goal", "tool", "result", "mistake"],
    "properties": {
        "goal": {"type": "string"},
        "tool": {"type": "string"},
        "result": {"enum": ["success", "failure", "unrelated"]},
        "mistake": {"type": "string"},
        "secrets": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
    },
}


def client_through(router) -> RouterClient:
    app = TestClient(create_app(router))

    def forward(request: httpx.Request) -> httpx.Response:
        r = app.post(request.url.path, content=request.content, headers={"content-type": "application/json"})
        return httpx.Response(r.status_code, json=r.json(), headers=dict(r.headers))

    return RouterClient("http://router.test", transport=httpx.MockTransport(forward))


def test_decoder_schema_drops_unsupported_keys_at_any_depth():
    cleaned = decoder_schema(SCHEMA)
    assert "uniqueItems" not in str(cleaned)
    assert cleaned["properties"]["result"] == SCHEMA["properties"]["result"]
    assert "uniqueItems" in str(SCHEMA)  # the caller's schema is not modified


def test_params_match_model1_vllm_settings():
    params = tagging_params(SCHEMA)
    assert (params["temperature"], params["max_tokens"], params["seed"]) == (0.0, TAG_MAX_TOKENS, 42)
    assert params["response_format"]["json_schema"]["schema"] == decoder_schema(SCHEMA)


def test_router_complete_sends_schema_to_the_local_model():
    router, local, cloud, clf = make_router(classifier=FakeClassifier(signals(complexity=0.4)))
    text = router_complete("Tag this event: <event>docker ps -a</event>", SCHEMA, client_through(router))

    assert text == "from local" and cloud.payloads == []
    sent = local.payloads[0]
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["response_format"]["json_schema"]["schema"] == decoder_schema(SCHEMA)
    assert sent["temperature"] == 0.0 and sent["max_tokens"] == TAG_MAX_TOKENS and sent["seed"] == 42
    assert "task" not in sent and "local_only" not in sent  # routing fields stay with the router


def test_tagging_stays_local_when_cloud_approval_excludes_it():
    settings = make_settings(routing_enabled=True, cloud_allowed=True, cloud_tasks="summarize,generate_artifact")
    clf = FakeClassifier(signals(complexity=1.9))
    router, local, cloud, _ = make_router(settings, classifier=clf)
    router_complete("Tag this event: <event>make build</event>", SCHEMA, client_through(router))
    assert cloud.payloads == [] and len(local.payloads) == 1 and clf.calls == []
