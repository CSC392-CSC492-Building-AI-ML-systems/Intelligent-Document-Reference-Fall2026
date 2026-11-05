"""Routing-stage demo: grade a request's complexity and sensitivity with Jev, and show the
scrubbed text when sensitivity is over the limit.

    python -m model_router.demo "Tag this event: docker ps -a"     # from runtime/
    python -m model_router.demo --samples
    python -m model_router.demo               # type requests interactively

Uses the JEV_* settings from the environment / .env. No chat model is called.
"""

import argparse
import os
import re
import sys
from dataclasses import dataclass

from model_router.classifier import Classifier, JevClassifier
from model_router.config import Settings
from model_router.policy import decide
from model_router.schemas import Decision, RouteRequest, RouteSignals
from model_router.scrub import RegexScrubber, Scrubber

LEVELS = ["trivial", "moderate", "demanding"]

SAMPLES = [
    "Tag this terminal event: `docker ps -a` printed 3 running containers.",
    "From this session (python 3.11, pip install failed on the setuptools backend until we pinned setuptools<70, "
    "then gunicorn on port 8000), generate a production multi-stage Dockerfile with a non-root user and explain each step.",
    "Summarize this event: export DB_PASSWORD=Pr0d-Secret! then psql -h 10.0.4.12 -U admin customers_prod",
    "export STRIPE_API_KEY=sk_live_51HxQpL2eZvKYlo2C0123456789abcd\n"
    "ssh deploy@10.20.30.40 'sudo systemctl restart payments'\n"
    "Write an incident post-mortem for why the payments deploy failed three times on AcmeBank's servers.",
    "Across my last five nginx sessions, explain how the config evolved and which change fixed the 502 errors.",
]


@dataclass
class DemoResult:
    text: str
    signals: RouteSignals
    decision: Decision
    sensitive_over_limit: bool
    scrubbed: str | None
    jev_saw_scrubbed_text: bool


def grade(text: str, classifier: Classifier, settings: Settings, scrubber: Scrubber, send_raw: bool = False) -> DemoResult:
    """Classify one request and decide what to show."""
    scrub_first = settings.jev_is_remote and not send_raw
    jev_input = scrubber.scrub(text) if scrub_first else text
    signals = classifier.classify([{"role": "user", "content": jev_input}])
    # Show the decision the router would make with routing on and the cloud approved.
    demo_settings = settings.model_copy(update={"routing_enabled": True, "cloud_allowed": True, "cloud_tasks": "*"})
    decision = decide(demo_settings, RouteRequest(messages=[{"role": "user", "content": text}]), signals)
    over = signals.sensitive >= settings.sensitive_gate
    return DemoResult(text, signals, decision, over, scrubber.scrub(text) if over else None, scrub_first)


class _Style:
    def __init__(self, color: bool) -> None:
        self.color = color

    def __call__(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text


def _bar(value: float, maximum: float, width: int = 20) -> str:
    filled = round(max(0.0, min(value / maximum, 1.0)) * width)
    return "█" * filled + "░" * (width - filled)


def render(result: DemoResult, settings: Settings, color: bool = True, index: int | None = None) -> str:
    s = _Style(color)
    sig = result.signals
    level = LEVELS[min(int(round(sig.complexity)), 2)]
    over_cplx = sig.complexity >= settings.complexity_threshold
    target = result.decision.target.upper()
    lines = []

    head = f"Request {index}" if index is not None else "Request"
    preview = " ".join(result.text.split())
    lines.append(s("1", head) + s("2", f"  {preview[:96]}{'…' if len(preview) > 96 else ''}"))
    lines.append(
        f"  Complexity   {s('36', _bar(sig.complexity, 2))}  {sig.complexity:4.2f} / 2  {level:<9}"
        f"  confidence {sig.complexity_confidence:.2f}"
        + s("2", f"   (cloud at ≥ {settings.complexity_threshold})" if not over_cplx else f"   (≥ {settings.complexity_threshold}: complex)")
    )
    sens_note = (s("1;33", f"over the limit of {settings.sensitive_gate}") if result.sensitive_over_limit
                 else s("2", f"under the limit of {settings.sensitive_gate}"))
    lines.append(f"  Sensitivity  {s('33' if result.sensitive_over_limit else '36', _bar(sig.sensitive, 1))}  {sig.sensitive:4.2f}"
                 f"               {sens_note}")
    lines.append(f"  Task type    {sig.task_type}" + s("2", f"  ({sig.task_type_confidence:.2f})"))
    route_color = "1;32" if target == "LOCAL" else "1;35"
    lines.append(f"  Route        {s(route_color, target)}  {result.decision.rule}" + s("2", f"   Jev {sig.latency_ms:.0f} ms · {sig.classifier_model}"))
    if result.jev_saw_scrubbed_text:
        lines.append(s("2", "  (Jev is hosted, so it was sent scrubbed text. Sensitivity reflects what survived scrubbing.)"))

    if result.scrubbed is not None:
        kinds: dict[str, int] = {}
        for kind in re.findall(r"\[REDACTED:(\w+)\]", result.scrubbed):
            kinds[kind] = kinds.get(kind, 0) + 1
        lines.append("")
        lines.append(s("1", "  Scrubbed output") + s("2", "  (what would leave the machine)"))
        for line in result.scrubbed.splitlines() or [""]:
            lines.append("    " + re.sub(r"\[REDACTED:\w+\]", lambda m: s("1;33", m[0]), line))
        summary = ", ".join(f"{k} ×{n}" for k, n in kinds.items()) or "none: the regex scrubber found nothing to remove"
        lines.append(s("2", f"  Redactions: {summary}"))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grade requests with Jev: complexity, sensitivity, scrubbed output.")
    parser.add_argument("text", nargs="*", help="request text (omit for interactive mode)")
    parser.add_argument("--samples", action="store_true", help="run five built-in AutoDocs-style requests")
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--send-raw", action="store_true",
                        help="with hosted Jev, send unscrubbed text (synthetic data only)")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if os.name == "nt":
        os.system("")  # turn on ANSI colors in the Windows console
    color = not args.no_color and sys.stdout.isatty()

    settings = Settings()
    classifier = JevClassifier(settings)
    scrubber = RegexScrubber()
    where = "hosted" if settings.jev_is_remote else "on this machine"
    print(f"Jev: {settings.jev_base_url} ({where}) · sensitivity limit {settings.sensitive_gate}"
          f" · complexity threshold {settings.complexity_threshold}\n")

    def run(text: str, index: int | None = None) -> bool:
        try:
            result = grade(text, classifier, settings, scrubber, send_raw=args.send_raw)
        except Exception as error:
            print(f"Could not reach Jev at {settings.jev_base_url}: {type(error).__name__}: {error}\n"
                  "Start a local Jev-compatible server, or set JEV_BASE_URL=https://api.typesafe.ai, "
                  "JEV_ALLOW_REMOTE=true and TYPESAFE_API_KEY in .env.")
            return False
        print(render(result, settings, color, index) + "\n")
        return True

    if args.samples:
        return 0 if all(run(text, i) for i, text in enumerate(SAMPLES, 1)) else 1
    if args.text:
        return 0 if run(" ".join(args.text)) else 1
    print("Type a request and press Enter (empty line to quit).")
    while True:
        try:
            text = input("> ").strip()
        except EOFError:
            return 0
        if not text:
            return 0
        run(text)


if __name__ == "__main__":
    sys.exit(main())
