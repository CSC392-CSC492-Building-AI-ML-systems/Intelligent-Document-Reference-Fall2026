"""KAN-127: ``--annotate model1`` uses Model 1 through the router."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from artifacts.postmortem import postmortems
from capture.live import Session
from capture.live.__main__ import _annotator_factory
from capture.live.daemon import CaptureDaemon, serve
from contracts import loads_session, validate_session
from understanding.modelio.rules import RuleAnnotator


class _StubRouterClient:
    """Stand-in for ``RouterClient.chat``: answers like the rule tagger (no real model)."""

    def chat(self, messages, *, task=None, local_only=False, **params):
        assert task == "tag_event"
        text = RuleAnnotator().complete("annotate", [], messages[-1]["content"])
        return type("Reply", (), {"text": text})()


def _write_cast(path: Path, frames: list) -> None:
    path.write_text(
        '{"version": 2, "width": 80, "height": 24}\n'
        + "".join(f"[{t}, \"o\", {json.dumps(s)}]\n" for t, _, s in frames),
        encoding="utf-8",
    )


def test_annotator_factory_model1_builds_router_path(monkeypatch):
    monkeypatch.setattr(
        "understanding.modelio.router.RouterModel",
        lambda **kw: type("M", (), {"name": "model-router", "complete": RuleAnnotator().complete})(),
    )
    factory = _annotator_factory("model1")
    header = {"id": "s", "source": "t", "consent": "synthetic", "license": "none",
              "redaction": {"version": "test"}}
    ann = factory(header)
    assert ann.model_name == "model1"


def test_model1_live_annotations_validate_and_downstream_can_read(tmp_path, monkeypatch):
    """Daemon + RouterModel path writes annotation events that post-mortem can read."""
    from understanding.modelio.router import RouterModel

    monkeypatch.setattr(
        "understanding.modelio.router.RouterModel",
        lambda **kw: RouterModel(client=_StubRouterClient()),
    )
    s = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24, now=1000.0)
    factory = _annotator_factory("model1")
    daemon = CaptureDaemon(s, factory)
    ready = threading.Event()
    threading.Thread(target=serve, args=(daemon,), kwargs={"ready": ready}, daemon=True).start()
    assert ready.wait(5)

    raw = s.dir / ".spool" / "raw.cast"
    _write_cast(raw, [[0.5, "o", "$ false\r\n"], [0.6, "o", "Error: boom\r\n"]])
    daemon.handle({"op": "pre", "cmd": "false", "cwd": str(tmp_path), "t": 0.5})
    daemon.handle({"op": "post", "exit": 1, "t": 0.7})
    out = daemon.handle({"op": "stop"})

    path = Path(out["events"])
    header, evs = loads_session(path.read_text(encoding="utf-8"))
    assert validate_session(header, evs) == []
    assert header.get("annotation", {}).get("model") == "model1"
    anns = [e for e in evs if e["type"] == "annotation"]
    assert anns, "model1 path must write at least one annotation event"
    # Post-mortem and knowledge both read the same annotated session file.
    reports = postmortems(header, evs)
    assert isinstance(reports, list)
    knowledge = pytest.importorskip("sessions.adapter", reason="knowledge/ not on PYTHONPATH")
    records = knowledge.adapt(header, evs)
    assert records, "knowledge adapter must accept the model1-annotated session"
