"""KAN-67 teacher step and distillation folders. The router is faked with ``httpx.MockTransport`` behind the real
``RouterClient``, so these tests prove the requests the tool sends without any network or model."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

from artifacts.trainrec.dataset import build
from evals.flywheel import distill as DI
from evals.flywheel import rationales as RA
from evals.flywheel import results as R
from evals.flywheel import train_sft as T

REPO = Path(__file__).resolve().parents[3]
SAMPLES = REPO / "data" / "samples" / "schema_v1_sessions"
FLYWHEEL = REPO / "evals" / "flywheel"


@pytest.fixture(scope="module")
def dataset(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("ds")
    build(sorted(SAMPLES.glob("*.events.jsonl")), d)
    return d


@pytest.fixture
def train_rows(dataset) -> list[dict]:
    return [json.loads(x) for x in (dataset / "sft.train.jsonl").read_text(encoding="utf-8").splitlines()]


def decisions(tmp_path, status="decided", chosen="Qwen2.5-7B-Instruct, local") -> Path:
    p = tmp_path / "DECISIONS.md"
    p.write_text("| id | Decision | Status | Chosen | Decided by | Date | Evidence |\n|---|---|---|---|---|---|---|\n"
                 f"| D-TEACHER | Which teacher? | **{status}** | {chosen} | mentors | 2026-12-01 | a link |\n",
                 encoding="utf-8")
    return p


class FakeRouter:
    """Answers /v1/chat/completions like the router does, and keeps every request body."""

    def __init__(self, text="Rationale: the build failed on a typo.\n{\"tool\": \"docker\", \"result\": \"failure\"}",
                 target="local"):
        self.text, self.target, self.requests = text, target, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        self.requests.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": self.text}}]},
                              headers={"x-route-target": self.target, "x-route-rule": "test-rule",
                                       "x-route-model": "teacher-under-test"})

    def client(self):
        return RA.router_client(base_url="http://router.test", transport=httpx.MockTransport(self))


# -- approval -------------------------------------------------------------------------------------------------


def test_the_committed_decisions_file_approves_no_teacher():
    with pytest.raises(RA.TeacherNotApproved, match="pending"):
        RA.approved_targets()


@pytest.mark.parametrize("chosen,targets", [("Qwen2.5-7B-Instruct, local", {"local"}),
                                            ("a cloud model via the router", {"cloud"}),
                                            ("local first, cloud when local is down", {"local", "cloud"})])
def test_a_decided_row_names_its_targets(tmp_path, chosen, targets):
    assert RA.approved_targets(decisions(tmp_path, chosen=chosen)) == targets


def test_decided_without_a_target_is_not_an_approval(tmp_path):
    with pytest.raises(RA.TeacherNotApproved, match="neither"):
        RA.approved_targets(decisions(tmp_path, chosen="Qwen2.5-7B-Instruct"))


def test_cli_refuses_without_approval_and_calls_nothing(tmp_path, dataset, capsys):
    fake = FakeRouter()
    out = tmp_path / "t.jsonl"
    assert RA.main(["--dataset", str(dataset), "--mode", "explain", "--out", str(out)], client=fake.client()) == 2
    assert "blocked-no-teacher" in capsys.readouterr().err
    assert fake.requests == [] and not out.exists()


@pytest.mark.parametrize("split", ["dev", "test"])
def test_cli_sends_train_rows_only(tmp_path, dataset, split, capsys):
    fake = FakeRouter()
    argv = ["--dataset", str(dataset), "--mode", "label", "--out", str(tmp_path / "t.jsonl"), "--split", split,
            "--decisions", str(decisions(tmp_path))]
    assert RA.main(argv, client=fake.client()) == 2 and fake.requests == []


def test_cli_refuses_an_out_file_in_git(tmp_path, dataset, capsys):
    argv = ["--dataset", str(dataset), "--mode", "label", "--out", str(FLYWHEEL / "t.jsonl"),
            "--decisions", str(decisions(tmp_path))]
    assert RA.main(argv, client=FakeRouter().client()) == 2
    assert "data/private" in capsys.readouterr().err and not (FLYWHEEL / "t.jsonl").exists()


# -- calls go through the router ------------------------------------------------------------------------------


def test_every_call_is_a_router_call_with_task_other_and_local_only(tmp_path, dataset, train_rows):
    fake = FakeRouter()
    out = tmp_path / "t.jsonl"
    argv = ["--dataset", str(dataset), "--mode", "label", "--out", str(out), "--limit", "3",
            "--decisions", str(decisions(tmp_path))]
    assert RA.main(argv, client=fake.client()) == 0
    assert len(fake.requests) == 3
    for body, row in zip(fake.requests, train_rows):
        assert body["task"] == "other" and body["local_only"] is True and body["temperature"] == 0.2
        assert body["messages"][0] == row["messages"][0]
        assert body["messages"][1]["content"].startswith(row["messages"][1]["content"])
        assert row["messages"][2]["content"] not in json.dumps(body)  # label mode: the teacher never sees gold
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert [x["id"] for x in lines] == [r["meta"]["id"] for r in train_rows[:3]]
    assert lines[0]["teacher"] == {"model": "teacher-under-test", "target": "local", "rule": "test-rule"}
    assert lines[0]["labels"]["tool"] == "docker" and lines[0]["rationale"] == "the build failed on a typo."


def test_explain_mode_shows_gold_and_keeps_only_the_explanation(tmp_path, train_rows):
    fake = FakeRouter(text="Because {the} exit code was 1 " + "word " * 100)
    out = tmp_path / "t.jsonl"
    counts = RA.generate(train_rows[:1], fake.client(), "explain", frozenset({"local"}), out)
    assert train_rows[0]["messages"][2]["content"] in fake.requests[0]["messages"][1]["content"]
    (line,) = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert "{" not in line["rationale"] and len(line["rationale"].split()) == RA.MAX_WORDS
    assert line["labels"] is None and counts["n_with_rationale"] == 1


def test_cloud_approved_lets_the_router_choose(tmp_path, train_rows):
    fake = FakeRouter(target="cloud")
    RA.generate(train_rows[:1], fake.client(), "label", frozenset({"local", "cloud"}), tmp_path / "t.jsonl")
    assert fake.requests[0]["local_only"] is False


def test_a_reply_from_an_unapproved_target_stops_the_run(tmp_path, dataset, capsys):
    fake = FakeRouter(target="cloud")
    out = tmp_path / "t.jsonl"
    argv = ["--dataset", str(dataset), "--mode", "label", "--out", str(out), "--decisions", str(decisions(tmp_path))]
    assert RA.main(argv, client=fake.client()) == 3
    assert len(fake.requests) == 1 and out.read_text(encoding="utf-8") == ""


def test_a_reply_without_json_keeps_the_rationale_and_drops_the_labels(tmp_path, train_rows):
    fake = FakeRouter(text="Rationale: it is a docker build. I am not sure of the labels.")
    counts = RA.generate(train_rows[:2], fake.client(), "label", frozenset({"local"}), tmp_path / "t.jsonl")
    assert counts["n_no_json"] == 2 and counts["n_with_labels"] == 0 and counts["n_with_rationale"] == 2


def test_a_second_run_resumes_after_the_rows_already_written(tmp_path, train_rows):
    out = tmp_path / "t.jsonl"
    RA.generate(train_rows[:2], FakeRouter().client(), "label", frozenset({"local"}), out)
    fake = FakeRouter()
    counts = RA.generate(train_rows[:4], fake.client(), "label", frozenset({"local"}), out)
    assert counts["n_skipped_done"] == 2 and len(fake.requests) == 2
    assert len(out.read_text(encoding="utf-8").splitlines()) == 4


def test_an_unreachable_router_stops_with_no_fallback(tmp_path, dataset, capsys):
    argv = ["--dataset", str(dataset), "--mode", "label", "--out", str(tmp_path / "t.jsonl"),
            "--decisions", str(decisions(tmp_path))]
    assert RA.main(argv, client=RA.router_client(base_url="http://127.0.0.1:9", timeout_s=2)) == 1
    assert "no fallback" in capsys.readouterr().err


def test_the_flywheel_folder_has_no_model_call_around_the_router():
    sys.path.insert(0, str(REPO / "runtime"))
    from model_router.check_calls import scan

    assert scan(FLYWHEEL, []) == []


# -- distillation folders -------------------------------------------------------------------------------------


def _outputs(rows, **over):
    return [{"id": r["meta"]["id"], "mode": "label", "rationale": "the command failed on a typo",
             "labels": {"tool": "docker", "result": "failure", "mistake": "typo"}, "parsed": True,
             "teacher": {"model": "teacher-under-test", "target": "local", "rule": "r"}, **over} for r in rows]


def test_rationale_folder_keeps_gold_after_the_reason_and_the_serving_parser_reads_it(tmp_path, dataset, train_rows):
    from understanding.streaming.annotator import parse_labels

    out = tmp_path / "rat"
    manifest = DI.build(dataset, out, "rationale", _outputs(train_rows[:5], mode="explain", labels=None))
    rows = [json.loads(x) for x in (out / "sft.train.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 5 and manifest["teacher"]["n_used"] == 5
    for new, old in zip(rows, train_rows):
        answer = new["messages"][-1]["content"]
        assert answer.startswith("Rationale: the command failed on a typo\n")
        assert new["messages"][:-1] == old["messages"][:-1]
        assert parse_labels(answer) == json.loads(old["messages"][-1]["content"])
    assert (out / "sft.dev.jsonl").read_bytes() == (dataset / "sft.dev.jsonl").read_bytes()
    assert not (out / "sft.test.jsonl").exists() and "test" not in manifest["splits"]
    assert set(manifest["teacher"]) <= R.TEACHER_KEYS


def test_labels_folder_uses_the_teacher_labels_and_drops_replies_without_json(tmp_path, dataset, train_rows):
    outs = _outputs(train_rows[:4])
    outs[1] = {**outs[1], "labels": None, "parsed": False}
    out = tmp_path / "distil"
    manifest = DI.build(dataset, out, "labels", outs)
    rows = [json.loads(x) for x in (out / "sft.train.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 3 and manifest["teacher"]["n_no_json"] == 1 and manifest["teacher"]["n_requested"] == 17
    assert all(r["meta"]["label_source"] == "teacher:teacher-under-test" for r in rows)
    body = json.loads(rows[0]["messages"][-1]["content"].split("\n", 1)[1])
    assert body["mistake"] == "typo" and set(body) >= {"goal", "depth", "summary"}  # full AnnotationStandard answer


def test_the_rule_stand_in_is_marked_and_trains_through_train_sft(tmp_path, dataset, train_rows, monkeypatch):
    out = tmp_path / "si"
    manifest = DI.build(dataset, out, "labels", DI.stand_in_outputs(train_rows, "rules"), stand_in="rules")
    assert manifest["teacher"]["stand_in"] is True and manifest["teacher"]["model"] == "rules-v2"
    ds = T.load_dataset(out)
    assert ds["teacher"] == manifest["teacher"]

    def no_stack():
        raise T.RunError("training dependencies are not installed (torch)")

    monkeypatch.setattr(T, "_stack", no_stack)
    from evals.flywheel import config as C

    cfg = C.check({"run_id": "s", "run_type": "cpu-smoke", "kind": "distill", "base_model": "none/none"})
    doc = T.run(cfg, out, tmp_path / "run", tmp_path / "s.json")
    assert doc["teacher"]["stand_in"] is True and R.validate(doc) == []


def test_a_distill_run_on_a_plain_folder_is_refused(tmp_path, dataset):
    from evals.flywheel import config as C

    cfg = C.check({"run_id": "s", "run_type": "cpu-smoke", "kind": "distill", "base_model": "none/none"})
    doc = T.run(cfg, dataset, tmp_path / "run", tmp_path / "s.json")
    assert doc["status"] == "failed" and "evals.flywheel.distill" in doc["reason"]


def test_distill_refuses_a_folder_in_git_and_the_stand_in_for_rationales(tmp_path, dataset, capsys):
    with pytest.raises(ValueError, match="data/private"):
        DI.build(dataset, FLYWHEEL / "x", "labels", [])
    assert DI.main(["--dataset", str(dataset), "--stand-in", "rules", "--mode", "rationale",
                    "-o", str(tmp_path / "o")]) == 2
    assert not (FLYWHEEL / "x").exists()
