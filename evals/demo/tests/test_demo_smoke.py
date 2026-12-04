"""The demo's commands all run on this checkout (KAN-132)."""

import importlib.util
import json

import pytest

from evals.demo.smoke import STEPS, main, run_all

# Steps that need nothing but the standard library, pytest and pydantic, so they must pass wherever this test runs.
NEEDS_NO_EXTRAS = {"B1", "B2", "B5", "E1", "E2", "E3", "E4", "E5", "E7", "E8"}
HAS_PYDANTIC = importlib.util.find_spec("pydantic") is not None


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    out = tmp_path_factory.mktemp("demo")
    return out, {r.step: r for r in run_all(out)}


def test_no_demo_step_fails(results):
    _, by_step = results
    assert {name: r.detail for name, r in by_step.items() if r.status == "failed"} == {}
    assert set(by_step) == {name for name, _ in STEPS}


@pytest.mark.skipif(not HAS_PYDANTIC, reason="the knowledge steps need pydantic")
def test_steps_that_need_no_model_or_extras_really_ran(results):
    _, by_step = results
    assert {name: by_step[name].detail for name in NEEDS_NO_EXTRAS if by_step[name].status != "passed"} == {}


def test_a_skipped_step_says_what_it_needs(results):
    _, by_step = results
    for r in by_step.values():
        if r.status == "skipped":
            assert "needs" in r.detail or "skipped" in r.detail or "did not build" in r.detail, r.step


def test_every_step_saves_its_output_and_the_summary_lists_them(results):
    out, by_step = results
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert [s["step"] for s in summary["steps"]] == [name for name, _ in STEPS]
    for name, r in by_step.items():
        text = (out / f"{name}.txt").read_text(encoding="utf-8")
        assert text.startswith(f"{name} · ") and r.status in text.splitlines()[1]


def test_no_planted_secret_is_left_in_the_saved_output(results):
    """Each recording is clean of its own planted values, and no secret appears in anything saved for the deck.
    A planted username can be an ordinary word in another recording, so only secret kinds are checked everywhere."""
    from capture.scrubbing.detect import SECRET_KINDS

    out, by_step = results
    if by_step["B2"].status != "passed":
        pytest.skip("B2 did not run")
    manifest = json.loads((out / "planted" / "manifest.json").read_text(encoding="utf-8"))
    saved = "".join(p.read_text(encoding="utf-8", errors="replace") for p in out.glob("*.txt"))
    everything = saved + "".join(p.read_text(encoding="utf-8", errors="replace") for p in (out / "scrubbed").glob("*.cast"))
    for case in manifest:
        own = (out / "scrubbed" / case["file"]).read_text(encoding="utf-8")
        assert [item["kind"] for item in case["planted"] if item["value"] in own] == [], case["name"]
        secrets = [item for item in case["planted"] if item["kind"] in SECRET_KINDS]
        assert [item["kind"] for item in secrets if item["value"] in everything] == [], case["name"]
    assert sum(item["kind"] in SECRET_KINDS for case in manifest for item in case["planted"]) > 10


def test_list_prints_the_steps_without_running_them(capsys, tmp_path):
    assert main(["--list", "--out", str(tmp_path / "unused")]) == 0
    printed = capsys.readouterr().out
    assert all(name in printed for name, _ in STEPS) and not (tmp_path / "unused").exists()


def test_only_runs_the_named_steps_and_what_they_depend_on(tmp_path):
    steps = [r.step for r in run_all(tmp_path, only={"E2"})]
    assert steps == ["E1", "E2"]


def test_b3_warms_the_classifier_with_a_long_timeout_before_the_graded_run(tmp_path, monkeypatch):
    """KAN-177: the classifier's first answer after a start can take longer than the router's 2 s, so B3 asks it
    once with time to spare before the graded command; the router's own timeout is left alone."""
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("pydantic_settings")
    import socket

    from evals.demo import smoke

    calls = []

    class FakeClassifier:
        def __init__(self, settings):
            calls.append(("warm-up", settings.jev_timeout_s))

        def classify(self, messages):
            calls.append(("classify",))
            raise TimeoutError("cold")  # a failed warm-up does not fail the step

        def close(self):
            calls.append(("close",))

    class FakeSocket:
        def close(self):
            pass

    monkeypatch.syspath_prepend(str(smoke.ROOT / "runtime"))  # as B3 does
    import model_router.classifier
    monkeypatch.setattr(model_router.classifier, "JevClassifier", FakeClassifier)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: FakeSocket())

    def graded(self, args, cwd=smoke.ROOT, check=True, pythonpath=None):
        calls.append(("graded", tuple(args)))
        return "-> local"

    monkeypatch.setattr(smoke.Demo, "run", graded)
    d = smoke.Demo(tmp_path)
    assert "routing decisions" in smoke.b3_what_may_leave(d)
    assert calls == [("warm-up", smoke.WARM_UP_TIMEOUT_S), ("classify",), ("close",),
                     ("graded", ("-m", "model_router.demo", "--samples"))]
    assert any("warm-up did not answer" in line for line in d.log)
    from model_router.config import Settings
    assert Settings.model_fields["jev_timeout_s"].default == 2.0  # the router still gives up after 2 s
