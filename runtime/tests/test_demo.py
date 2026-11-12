"""The routing-stage demo, run against a mocked Jev server."""

import json

import httpx2

from conftest import make_settings
from model_router.classifier import JevClassifier
from model_router.demo import SAMPLES, grade, render
from model_router.scrub import RegexScrubber


def jev_answering(complexity: float, sensitive: float, seen: list | None = None) -> JevClassifier:
    def handler(request):
        if seen is not None:
            seen.append(json.loads(request.content)["state"])
        return httpx2.Response(200, json={
            "model": "jev-test", "usage": {"input_tokens": 1, "output_tokens": 1},
            "answers": {
                "complexity": {"type": "score", "score": complexity, "confidence": 0.9,
                               "legend": {"0": "a", "1": "b", "2": "c"}, "probabilities": {"0": 0.1, "1": 0.1, "2": 0.8}},
                "task_type": {"type": "choice", "choice": "summarize", "confidence": 0.7, "probabilities": {"summarize": 0.7}},
                "sensitive": {"type": "noul", "noul": sensitive},
            },
        })

    return JevClassifier(make_settings(jev_compression=False), transport=httpx2.MockTransport(handler))


def test_low_sensitivity_shows_grades_without_scrubbed_output():
    settings = make_settings()
    result = grade(SAMPLES[0], jev_answering(0.2, 0.05), settings, RegexScrubber())
    out = render(result, settings, color=False)
    assert "0.20 / 2" in out and "trivial" in out and "under the limit" in out
    assert "Scrubbed output" not in out and result.scrubbed is None
    assert "LOCAL" in out and "simple" in out


def test_high_sensitivity_shows_scrubbed_output():
    settings = make_settings()
    result = grade(SAMPLES[3], jev_answering(1.8, 0.93), settings, RegexScrubber())
    out = render(result, settings, color=False)
    assert "over the limit" in out and "Scrubbed output" in out
    assert "sk_live_51HxQpL2eZvKYlo2C0123456789abcd" not in out.split("Scrubbed output")[1]
    assert "[REDACTED:secret]" in out and "[REDACTED:ip]" in out
    assert "LOCAL" in out and "sensitive" in out  # complex, but sensitive keeps it local


def test_local_jev_sees_raw_text():
    seen: list = []
    grade(SAMPLES[2], jev_answering(0.5, 0.9, seen), make_settings(), RegexScrubber())
    assert "Pr0d-Secret!" in seen[0]


def test_hosted_jev_gets_scrubbed_text_unless_send_raw():
    remote = make_settings(jev_base_url="https://api.typesafe.ai", jev_allow_remote=True)
    seen: list = []
    result = grade(SAMPLES[2], jev_answering(0.5, 0.2, seen), remote, RegexScrubber())
    assert "Pr0d-Secret!" not in seen[0] and result.jev_saw_scrubbed_text
    grade(SAMPLES[2], jev_answering(0.5, 0.2, seen), remote, RegexScrubber(), send_raw=True)
    assert "Pr0d-Secret!" in seen[1]
