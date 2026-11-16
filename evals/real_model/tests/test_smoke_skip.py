"""KAN-128: skip path needs no served model."""

from evals.real_model.smoke import main, router_ready


def test_smoke_skips_when_router_is_down(monkeypatch, tmp_path):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    out = tmp_path / "report.json"
    assert main(["--out", str(out)]) == 0
    report = __import__("json").loads(out.read_text(encoding="utf-8"))
    assert report["skipped"] is True and report["ready"] is False


def test_require_model_fails_when_router_is_down(monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    assert main(["--require-model"]) == 1


def test_router_ready_false_on_dead_port(monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    ok, reason = router_ready(timeout_s=0.5)
    assert ok is False and "127.0.0.1:9" in reason