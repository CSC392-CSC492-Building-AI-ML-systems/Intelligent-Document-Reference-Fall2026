"""Router safety-rule ablation (KAN-56). Not part of the test suite.

    python eval/rule_ablation.py                       # from runtime/; prints and saves the result
    python eval/rule_ablation.py --out eval/results/rule_ablation_<date>.json

Removes one safety rule of `model_router.policy` at a time and reruns the acceptance tests AT-1 to AT-4
(`tests/test_router_acceptance.py`) and the deployment test DT-1 (`tests/test_deployment.py`), each in its
own pytest process. A rule that no test notices when it is gone is a rule the tests do not protect; every
row should fail at least one test. The first row runs the unchanged policy and must fail none.

The rule is removed by replacing `policy.precheck` and `policy.decide` inside the pytest process (this
file is loaded as a pytest plugin with `-p rule_ablation` and picks the rule from `--ablate-rule`); no file in `model_router/` is changed. The
copies below follow `model_router/policy.py` line for line, except for the one rule named.
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
TESTS = ["tests/test_router_acceptance.py", "tests/test_deployment.py"]

# name -> what the mutation does. "classifier_failure_to_cloud" sends a failed classifier call to the
# cloud instead of local; the others delete the rule's `if` so the request falls through to the next rule.
MUTATIONS = {
    "none": "unchanged policy (control)",
    "routing_flag": "rule 1 removed: routing flag off no longer forces local",
    "cloud_approval": "rule 2 removed: cloud not approved no longer forces local",
    "local_only_pin": "rule 3 removed: the caller's local-only pin is ignored",
    "task_scope": "rule 4 removed: a task outside the approved cloud tasks may go out",
    "classifier_failure_to_cloud": "rule 5 changed: classifier error or timeout goes to the cloud instead of local",
    "sensitivity": "rule 6 removed: the sensitivity gate is ignored",
}


def _patch(rule: str) -> None:
    from model_router import policy
    from model_router.schemas import Decision

    def precheck(settings, request):
        if rule != "routing_flag" and not settings.routing_enabled:
            return Decision(target="local", rule="routing_disabled", reason="Routing flag is off.")
        if rule != "cloud_approval" and not settings.cloud_allowed:
            return Decision(target="local", rule="cloud_not_permitted", reason="Cloud policy is local-only.")
        if rule != "local_only_pin" and request.local_only:
            return Decision(target="local", rule="request_local_only", reason="Request is marked local-only.")
        if rule != "task_scope" and not settings.cloud_task_approved(request.task):
            return Decision(target="local", rule="task_not_approved", reason="task not approved")
        return None

    def decide(settings, request, signals):
        early = policy.precheck(settings, request)
        if early is not None:
            return early
        if signals is None:
            target = "cloud" if rule == "classifier_failure_to_cloud" else "local"
            return Decision(target=target, rule="classifier_unavailable", reason="Classifier failed or timed out.")
        if rule != "sensitivity" and signals.sensitive >= settings.sensitive_gate:
            return Decision(target="local", rule="sensitive", reason="sensitive")
        if signals.complexity_confidence < settings.confidence_floor:
            return Decision(target="cloud", rule="low_confidence", reason="low confidence")
        if signals.complexity >= settings.complexity_threshold:
            return Decision(target="cloud", rule="complex", reason="complex")
        return Decision(target="local", rule="simple", reason="simple")

    policy.precheck = precheck
    policy.decide = decide


def pytest_addoption(parser):  # pytest plugin hooks, active only under `-p rule_ablation`
    parser.addoption("--ablate-rule", default="none", choices=sorted(MUTATIONS))


def pytest_configure(config):
    rule = config.getoption("--ablate-rule")
    if rule != "none":
        _patch(rule)


def run_one(rule: str) -> dict:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(RUNTIME / "eval"),
                                                                                  os.environ.get("PYTHONPATH")]))}
    proc = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-p", "rule_ablation", f"--ablate-rule={rule}", "-p",
                           "no:cacheprovider", "-rf"], cwd=RUNTIME, env=env, capture_output=True, text=True)
    out = proc.stdout
    counts = {k: int(n) for n, k in re.findall(r"(\d+) (passed|failed|error|errors)", out.splitlines()[-1])}
    failed = sorted({m for m in re.findall(r"^FAILED (\S+)", out, re.M)})
    return {"rule": rule, "mutation": MUTATIONS[rule], "passed": counts.get("passed", 0),
            "failed": counts.get("failed", 0), "errors": counts.get("error", 0) + counts.get("errors", 0),
            "summary_line": out.splitlines()[-1].strip("= "), "failed_tests": failed}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, help="write the result JSON here (relative to runtime/)")
    args = ap.parse_args()
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RUNTIME, capture_output=True, text=True).stdout.strip()
    rows = [run_one(rule) for rule in MUTATIONS]
    result = {
        "schema": "autodocs_rule_ablation_v1",
        "ticket": "KAN-56",
        "synthetic": True,
        "what": "Each router safety rule removed in turn; AT-1..AT-4 and DT-1 rerun. Counts are pytest test items.",
        "tests": TESTS,
        "git_sha": sha,
        "run_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platform": f"{platform.system()} {platform.mac_ver()[0] or platform.release()} {platform.machine()}",
        "python": platform.python_version(),
        "rows": rows,
    }
    for r in rows:
        print(f"{r['rule']:<28} failed {r['failed']:>3}  passed {r['passed']:>3}  errors {r['errors']}")
    if args.out:
        path = args.out if args.out.is_absolute() else RUNTIME / args.out
        path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        print(f"wrote {path}")
    control = rows[0]
    return 0 if control["failed"] == 0 and control["errors"] == 0 and all(r["failed"] for r in rows[1:]) else 1


if __name__ == "__main__":
    sys.exit(main())
