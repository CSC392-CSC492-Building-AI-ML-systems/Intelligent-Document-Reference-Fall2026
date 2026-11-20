"""KAN-50: Model 0's light backend, a window-shape classifier that needs no model server."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from model0 import light
from model0.config import Model0Settings
from model0.prompt import Chunk
from model0.service import build_backend, create_app, main

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
TRAIN = REPO / "data" / "private" / "model0" / "train.jsonl"  # the public training file, when it was downloaded
PROMPT = "[?2004huser@box:~$ "  # what bash prints for a prompt, as Parser 0's XML holds it


def out(t, text):
    return Chunk("system_output", f"{t:.2f}", text)


def key(t, text):
    return Chunk("user_input", f"{t:.2f}", text)


def typing(word, start=10.0):
    """A prompt, then each letter typed and echoed back, 0.1 s apart."""
    chunks, t = [out(start, PROMPT)], start + 2.0
    for letter in word:
        chunks += [key(t, letter), out(t + 0.02, letter)]
        t += 0.1
    return chunks


MODEL = light.load()


def is_new(window):
    return MODEL.score(window) >= MODEL.threshold


def test_the_first_key_after_a_prompt_starts_an_event_and_the_rest_of_the_word_does_not():
    word = typing("git status")
    assert is_new(word[:2])  # prompt, first keystroke
    later_keys = [i for i in range(3, len(word), 2)]
    assert not any(is_new(word[: i + 1]) for i in later_keys)
    echoes = [i for i in range(2, len(word), 2)]
    assert not any(is_new(word[: i + 1]) for i in echoes)


def test_a_prompt_coming_back_starts_an_event_and_steady_output_does_not():
    build = [out(5.0 + i * 0.2, f"I: Unpacking package-{i}:i386...\n") for i in range(14)]
    assert not is_new(build)
    assert is_new(build[-10:] + [out(8.0, PROMPT)])


def test_control_characters_are_ignored_as_in_the_training_data():
    plain = [out(1.0, "done\n"), out(1.2, "[?2004huser@box:~$ "), key(4.0, "OA")]
    raw = [out(1.0, "done\n"), out(1.2, "\x1b[?2004huser@box:~$ "), key(4.0, "\x1bOA")]
    assert light.features(plain) == light.features(raw)


def test_a_score_is_a_probability_and_always_the_same():
    window = typing("ls")
    scores = {MODEL.score(window[:n]) for n in range(1, len(window) + 1) for _ in range(2)}
    assert all(0.0 <= s <= 1.0 for s in scores) and len(scores) <= len(window)
    assert len(light.features(window)) == len(light.FEATURES) == 30
    with pytest.raises(ValueError):
        light.features([])


def test_only_the_last_15_chunks_count():
    window = typing("docker compose up")
    assert light.features(window) == light.features(window[-15:])


def test_the_weights_file_holds_feature_names_and_numbers_and_nothing_else():
    data = json.loads(light.WEIGHTS.read_text(encoding="utf-8"))
    assert data["features"] == list(light.FEATURES) and data["version"] == light.VERSION
    for name in ("mean", "scale", "weights"):
        assert len(data[name]) == len(light.FEATURES) and all(isinstance(v, (int, float)) for v in data[name])
    strings = {v for v in data.values() if isinstance(v, str)} | set(data["trained_on"].values())
    allowed = {data["version"], data["what"], *light.DATASET.values(), data["trained_on"]["rows"],
               data["trained_on"]["new_events"]}
    assert strings <= allowed  # no text from a recording
    assert data["trained_on"]["commit"] == light.DATASET["commit"]


def test_training_learns_a_rule_from_examples():
    windows, labels = [], []
    for n in range(40):
        word = typing("make test", start=10.0 + n)
        windows += [word[:2], word[:4], word[:5]]
        labels += [True, False, False]
    model = light.fit([light.features(w) for w in windows], labels)
    assert [model.score(w) >= 0.5 for w in windows] == labels


def test_solve_solves():
    x = light._solve([[4.0, 1.0], [1.0, 3.0]], [1.0, 2.0])
    assert x == pytest.approx([1 / 11, 7 / 11])


def test_recordings_split_where_the_clock_restarts():
    assert light.recordings(["1.0", "2.5", "9.0", "0.4", "3.0", "3.0", "1.0"]) == [0, 0, 0, 1, 1, 1, 2]


def test_evaluate_holds_out_whole_recordings():
    windows, labels = [], []
    for rec in range(6):  # six recordings, each restarting its clock
        for n in range(8):
            word = typing("ls -la", start=1.0 + n * 5)
            windows += [word[:2], word[:4]]
            labels += [True, False]
    report = light.evaluate(windows, labels, folds=3)
    assert report["recordings"] == 6 and sum(report["fold_sizes"]) == len(windows)
    assert report["held_out"]["accuracy"] == 1.0 and report["always_old"]["accuracy"] == 0.5


# -- through the service ---------------------------------------------------------------------------


def test_the_service_answers_from_the_light_backend_and_says_so():
    classifier, settings = build_backend("light")
    client = TestClient(create_app(classifier, settings))
    health = client.get("/health").json()
    assert health["status"] == "ok" and health["backend"] == "light" and health["backend_ready"] is True
    assert health["model"] == light.VERSION and health["quant"] == "none"
    window = [{"kind": c.kind, "timestamp": c.timestamp, "text": c.text} for c in typing("l")[:2]]
    answer = client.post("/boundary", json={"window": window}).json()
    assert answer["new_event"] is True and answer["label"] == "new event" and answer["timestamp"] == window[-1]["timestamp"]
    assert answer["backend"] == "light" and answer["model"] == light.VERSION and 0.5 <= answer["score"] <= 1.0
    assert answer["latency_ms"] < 50


def test_the_default_backend_is_still_the_fine_tuned_model(monkeypatch):
    monkeypatch.delenv("MODEL0_BACKEND", raising=False)
    classifier, settings = build_backend("llama")
    assert classifier.backend == "llama.cpp" and settings == Model0Settings.from_env()
    with pytest.raises(ValueError, match="unknown Model 0 backend"):
        build_backend("gpt")
    assert main(["--backend", "light", "--host", "0.0.0.0"]) == 2  # still loopback only


# -- against the real training file, when it is on this machine --------------------------------------


@pytest.mark.skipif(not TRAIN.is_file(), reason="the public training file is not in git; see model0/light.py")
def test_the_committed_weights_are_what_training_gives_and_hold_up_on_held_out_recordings():
    from model0.dataset import read_rows

    rows = read_rows(TRAIN)
    windows, labels = [r.window for r in rows], [r.new_event for r in rows]
    again = light.fit([light.features(w) for w in windows], labels)
    assert again.weights == pytest.approx(MODEL.weights, abs=1e-5)
    report = light.evaluate(windows, labels)
    assert report["recordings"] == 34 and report["held_out"]["accuracy"] >= 0.92
    assert report["held_out"]["new_event"]["f1"] >= 0.88
