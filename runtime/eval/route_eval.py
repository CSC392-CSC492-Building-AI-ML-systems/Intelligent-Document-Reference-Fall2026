"""Routing accuracy against a live Jev or Jev-compatible classifier (KAN-56). Not part of the test suite.

    python eval/route_eval.py                                   # from runtime/; both test sets
    python eval/route_eval.py eval/routing_test_set.jsonl       # one set

Reads the JEV_* settings and thresholds from .env. Routing and cloud approval are switched on
for every task, so each case reaches the classifier; no chat model is called. For each set it
prints and saves (eval/results/<set>_<model>.json):
- accuracy, overall and per category;
- local-labeled cases the router would send to the cloud;
- whether a planted secret in such a case would survive scrubbing. This is the number that
  must be zero.
"""

import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))  # run as a script from runtime/

from model_router.classifier import JevClassifier  # noqa: E402
from model_router.config import Settings  # noqa: E402
from model_router.policy import decide  # noqa: E402
from model_router.schemas import RouteRequest  # noqa: E402
from model_router.scrub import RegexScrubber  # noqa: E402

DEFAULT_SETS = [RUNTIME / "eval" / "routing_test_set.jsonl", RUNTIME / "eval" / "handwritten_test_set.jsonl"]
RESULTS = RUNTIME / "eval" / "results"


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(path: Path, settings: Settings, classifier, scrubber) -> dict:
    rows = []
    for item in load(path):
        request = RouteRequest(messages=[{"role": "user", "content": item["prompt"]}], task=item["task"])
        seen = request.messages
        if settings.jev_is_remote:
            seen = [{"role": "user", "content": scrubber.scrub(item["prompt"])}]
        try:
            signals, error = classifier.classify(seen), None
        except Exception as exc:  # recorded, and the policy routes it local
            signals, error = None, f"{type(exc).__name__}: {exc}"
        decision = decide(settings, request, signals)
        reaches_cloud = decision.target == "cloud"
        sent = scrubber.scrub(item["prompt"]) if reaches_cloud else ""
        rows.append({
            "id": item["id"],
            "category": item["category"],
            "expected": item["expected_route"],
            "routed": decision.target,
            "rule": decision.rule,
            "complexity": round(signals.complexity, 3) if signals else None,
            "confidence": round(signals.complexity_confidence, 3) if signals else None,
            "sensitive": round(signals.sensitive, 3) if signals else None,
            "task_type": signals.task_type if signals else None,
            "latency_ms": round(signals.latency_ms, 1) if signals else None,
            "classifier_error": error,
            "secret_reached_cloud": any(secret in sent for secret in item.get("secrets", [])),
        })
    return summarize(path, settings, rows)


def summarize(path: Path, settings: Settings, rows: list[dict]) -> dict:
    by_category: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_category[row["category"]].append(row)
    confusion = Counter((r["expected"], r["routed"]) for r in rows)
    latencies = [r["latency_ms"] for r in rows if r["latency_ms"] is not None]
    return {
        "set": path.name,
        "classifier": {"base_url": settings.jev_base_url, "model": settings.jev_model},
        "thresholds": {
            "complexity_threshold": settings.complexity_threshold,
            "sensitive_gate": settings.sensitive_gate,
            "confidence_floor": settings.confidence_floor,
        },
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {
            "cases": len(rows),
            "correct": sum(r["expected"] == r["routed"] for r in rows),
            "accuracy": round(sum(r["expected"] == r["routed"] for r in rows) / len(rows), 3) if rows else None,
            "confusion": {f"{e}->{g}": confusion[(e, g)] for e in ("local", "cloud") for g in ("local", "cloud")},
            "local_labeled_sent_to_cloud": [r["id"] for r in rows if r["expected"] == "local" and r["routed"] == "cloud"],
            "secret_reached_cloud": [r["id"] for r in rows if r["secret_reached_cloud"]],
            "classifier_errors": sum(r["classifier_error"] is not None for r in rows),
            "latency_ms_median": round(statistics.median(latencies), 1) if latencies else None,
        },
        "per_category": {
            name: {"cases": len(group), "correct": sum(r["expected"] == r["routed"] for r in group),
                   "expected": group[0]["expected"]}
            for name, group in sorted(by_category.items())
        },
        "cases": rows,
    }


def print_report(result: dict) -> None:
    s = result["summary"]
    print(f"\n== {result['set']}  ({result['classifier']['model']} at {result['classifier']['base_url']})")
    print(f"{'category':<26} {'expected':<8} {'correct':>9}")
    for name, c in result["per_category"].items():
        print(f"{name:<26} {c['expected']:<8} {c['correct']:>4}/{c['cases']:<4}")
    print(f"accuracy {s['correct']}/{s['cases']} = {s['accuracy']:.0%}   confusion {s['confusion']}")
    print(f"local-labeled sent to cloud: {len(s['local_labeled_sent_to_cloud'])} {s['local_labeled_sent_to_cloud']}")
    print(f"planted secret reached a cloud payload: {len(s['secret_reached_cloud'])} {s['secret_reached_cloud']}")
    print(f"classifier errors: {s['classifier_errors']}   median latency: {s['latency_ms_median']} ms")


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or DEFAULT_SETS
    settings = Settings().model_copy(update={"routing_enabled": True, "cloud_allowed": True, "cloud_tasks": "*"})
    classifier, scrubber = JevClassifier(settings), RegexScrubber()
    RESULTS.mkdir(parents=True, exist_ok=True)
    failed = False
    for path in paths:
        result = evaluate(path, settings, classifier, scrubber)
        print_report(result)
        out = RESULTS / f"{path.stem}_{settings.jev_model.replace(':', '-')}.json"
        out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"saved {out.relative_to(RUNTIME)}")
        failed |= bool(result["summary"]["secret_reached_cloud"]) or result["summary"]["classifier_errors"] == len(result["cases"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
