import json

import httpx2
import pytest

from conftest import make_settings
from model_router.classifier import JevClassifier, conversation_text
from model_router.config import Settings

JEV_RESPONSE = {
    "model": "jev-1.13.0",
    "usage": {"input_tokens": 40, "output_tokens": 3},
    "answers": {
        "complexity": {"type": "score", "score": 1.7, "confidence": 0.85,
                       "legend": {"0": "trivial", "1": "moderate", "2": "demanding"},
                       "probabilities": {"0": 0.05, "1": 0.2, "2": 0.75}},
        "task_type": {"type": "choice", "choice": "generate_artifact", "confidence": 0.8,
                      "probabilities": {"tag_event": 0.05, "summarize": 0.05, "generate_artifact": 0.8,
                                        "qa": 0.05, "other": 0.05}},
        "sensitive": {"type": "noul", "noul": 0.12},
    },
}


def make_classifier(handler):
    return JevClassifier(make_settings(jev_compression=False), transport=httpx2.MockTransport(handler))


def test_classify_sends_three_questions_and_parses_answers():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json=JEV_RESPONSE)

    sig = make_classifier(handler).classify([{"role": "user", "content": "Generate a Dockerfile"}])
    assert seen["url"] == "http://localhost:11436/v1/systemone"
    assert set(seen["body"]["questions"]) == {"complexity", "task_type", "sensitive"}
    assert seen["body"]["questions"]["complexity"]["type"] == "score"
    assert "Generate a Dockerfile" in seen["body"]["state"]
    assert (sig.complexity, sig.complexity_confidence, sig.task_type, sig.sensitive) == (1.7, 0.85, "generate_artifact", 0.12)
    assert sig.complexity_probabilities == {0: 0.05, 1: 0.2, 2: 0.75}
    assert sig.classifier_model == "jev-1.13.0"


def test_the_default_settings_suit_laya():
    """KAN-133: the default JEV_BASE_URL is Laya, so the other defaults must work with Laya.
    Laya can't read zstd bodies, and typesafe-sdk compresses whenever zstd is available
    (Python 3.14+), so compression is off unless JEV_COMPRESSION=true. Laya auto-routes a
    Jev id such as jev-latest, so the model default can stay."""
    fields = Settings.model_fields
    assert fields["jev_base_url"].default == "http://localhost:11436"
    assert fields["jev_compression"].default is False
    assert "/" not in fields["jev_model"].default  # Laya refuses a path or Hub id, but not a Jev id


def test_server_error_raises():
    clf = make_classifier(lambda request: httpx2.Response(500, json={"detail": "boom"}))
    with pytest.raises(Exception):
        clf.classify([{"role": "user", "content": "x"}])


def test_conversation_text_keeps_the_tail():
    msgs = [{"role": "user", "content": "a" * 100}, {"role": "user", "content": [{"type": "text", "text": "END"}]}]
    text = conversation_text(msgs, 10)
    assert len(text) == 10 and text.endswith("END")
