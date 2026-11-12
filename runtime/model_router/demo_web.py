"""Web front end for the routing-stage demo.

    python -m model_router.demo_web 8766      # from runtime/, then open http://localhost:8766

Type a request and see Jev's complexity and sensitivity grades, where the router would send
it, and the censored text when sensitivity is over the limit. No chat model is called.
"""

import re
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from model_router.classifier import Classifier, JevClassifier
from model_router.config import Settings
from model_router.demo import LEVELS, SAMPLES, grade
from model_router.scrub import RegexScrubber, Scrubber

PAGE = Path(__file__).with_name("demo_page.html")


class GradeBody(BaseModel):
    text: str
    send_raw: bool = False


def create_app(settings: Settings | None = None, classifier: Classifier | None = None, scrubber: Scrubber | None = None) -> FastAPI:
    settings = settings or Settings()
    classifier = classifier or JevClassifier(settings)
    scrubber = scrubber or RegexScrubber()
    app = FastAPI(title="Routing demo")

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return PAGE.read_text(encoding="utf-8")

    @app.get("/api/config")
    def config() -> dict:
        return {
            "jev_base_url": settings.jev_base_url,
            "jev_model": settings.jev_model,
            "jev_hosted": settings.jev_is_remote,
            "sensitive_gate": settings.sensitive_gate,
            "complexity_threshold": settings.complexity_threshold,
            "confidence_floor": settings.confidence_floor,
            "samples": SAMPLES,
        }

    @app.post("/api/grade")
    def grade_text(body: GradeBody) -> JSONResponse:
        if not body.text.strip():
            return JSONResponse({"error": "Type a request first."}, status_code=400)
        try:
            result = grade(body.text, classifier, settings, scrubber, send_raw=body.send_raw)
        except Exception as error:
            return JSONResponse(
                {"error": f"Could not reach Jev at {settings.jev_base_url} ({type(error).__name__}: {error}). "
                          "Start Laya (scripts/start-demo.ps1) or check JEV_BASE_URL in .env."},
                status_code=502,
            )
        sig = result.signals
        redactions: dict[str, int] = {}
        for kind in re.findall(r"\[REDACTED:(\w+)\]", result.scrubbed or ""):
            redactions[kind] = redactions.get(kind, 0) + 1
        return JSONResponse({
            "complexity": sig.complexity,
            "complexity_level": LEVELS[min(int(round(sig.complexity)), 2)],
            "complexity_confidence": sig.complexity_confidence,
            "sensitive": sig.sensitive,
            "task_type": sig.task_type,
            "task_type_confidence": sig.task_type_confidence,
            "latency_ms": round(sig.latency_ms, 1),
            "classifier_model": sig.classifier_model,
            "target": result.decision.target,
            "rule": result.decision.rule,
            "reason": result.decision.reason,
            "sensitive_over_limit": result.sensitive_over_limit,
            "scrubbed": result.scrubbed,
            "redactions": redactions,
            "jev_saw_scrubbed_text": result.jev_saw_scrubbed_text,
        })

    return app


def main() -> int:
    import uvicorn

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    print(f"Routing demo: http://localhost:{port}")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
