"""Model calls inside this pipeline (streaming annotation, interviewer, benchmark).

Every call uses one small interface:

    model.complete(task, evidence_ids, prompt) -> str

* ``task``: what is asked ("annotate", "interview", ...);
* ``evidence_ids``: the events the prompt is about (``session#event``), used
  for replay, logging and citations;
* ``prompt``: the full text sent. It must already be scrubbed.

This is not the runtime or the router. In production, wrap the local/cloud
model router (``runtime/model_router``, KAN-9) in an object with this method.
Implementations here: ``contracts.fixtures.ReplayModel`` (tests) and
``understanding.modelio.rules.RuleAnnotator`` (a no-model stand-in; the
official tagging baselines are in ``understanding/tagging``).

Two wrappers every caller in this pipeline uses:

* ``Guarded(model)``: refuses any prompt in which the scrubber still finds
  something to replace (defence in depth for the KAN-36 "prompts" sink);
* ``Logged(model, log)``: records task, evidence ids, sizes and timing,
  never prompt or reply text.

and one for calls made while someone waits, such as the capture daemon's
annotator, which runs inside a shell hook (KAN-139):

* ``Bounded(model, timeout_s, retry_after_s)``: a call that fails or takes
  longer than ``timeout_s`` raises ``ModelUnavailable``, and for the next
  ``retry_after_s`` seconds calls fail at once instead of waiting again.
  ``timeout_s`` is the latency limit for live annotation: in the capture
  daemon (2 s), a model that needs longer per event never annotates live; its
  events are listed as unannotated, to be annotated after the session.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Callable, Protocol, runtime_checkable


@runtime_checkable
class Model(Protocol):
    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str: ...


class UnscrubbedPrompt(RuntimeError):
    """Raised instead of sending a prompt that still contains secrets or PII.
    The message names only the kinds found, never the values."""


class Guarded:
    def __init__(self, model: Model, scrubber_factory: Callable | None = None) -> None:
        from capture.scrubbing import Scrubber

        self.model = model
        self._new = scrubber_factory or Scrubber

    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str:
        s = self._new()
        # prompts embed events as JSON: scan what the text means (a backslash-n is a newline),
        # not its escaped spelling, so 'password: <backslash>nWelcome' isn't read as a password
        text = _json_unescape(prompt)
        clean = s.scrub_text(text)
        if clean != text:
            raise UnscrubbedPrompt(f"prompt for {task!r} still contains: {sorted(s.map.counts())}")
        return self.model.complete(task, evidence_ids, prompt)


_ESC = {'n': chr(10), 't': chr(9), 'r': chr(13), 'b': chr(8), 'f': chr(12), '"': '"', chr(92): chr(92), '/': '/'}
_JSON_ESCAPE = re.compile(chr(92) * 2 + r'(u[0-9a-fA-F]{4}|["' + chr(92) * 2 + r'/bfnrt])')


def _json_unescape(text: str) -> str:
    def sub(m: re.Match) -> str:
        c = m.group(1)
        return chr(int(c[1:], 16)) if c.startswith('u') else _ESC[c]

    return _JSON_ESCAPE.sub(sub, text)


class ModelUnavailable(RuntimeError):
    """The model or the router in front of it didn't answer in time, or answered with an error.
    The event is left unannotated; the message names only the cause's type."""


class Bounded:
    """A model call that a waiting caller can afford. The call runs in a daemon thread: a
    hung model or router can't be interrupted, so it is left to finish (or not) on its own,
    and its late reply is dropped. After a failure, calls fail at once for retry_after_s,
    so a stopped router costs one timeout, not one per event. Calls that timed out and still
    wait are capped at max_waiting: past that, calls fail at once, so a model that hangs for
    good can't pile up threads (each holding a request), and one that comes back is used again.
    UnscrubbedPrompt and KeyError (a replay miss) pass through unchanged: they are answers
    about this prompt, not outages."""

    def __init__(self, model: Model, timeout_s: float = 2.0, retry_after_s: float = 30.0,
                 clock: Callable[[], float] = time.monotonic, max_waiting: int = 2) -> None:
        self.model = model
        self.max_waiting = max_waiting
        self.timeout_s = timeout_s
        self.retry_after_s = retry_after_s
        self.clock = clock
        self.down_until = float("-inf")
        self.waiting: list[threading.Thread] = []  # calls that timed out and haven't returned yet

    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str:
        if self.clock() < self.down_until:
            raise ModelUnavailable("the model failed recently; not retried yet")
        self.waiting = [w for w in self.waiting if w.is_alive()]
        if len(self.waiting) >= self.max_waiting:
            raise ModelUnavailable(f"{len(self.waiting)} earlier calls are still waiting for the model")
        box: dict = {}

        def call() -> None:
            try:
                box["reply"] = self.model.complete(task, evidence_ids, prompt)
            except BaseException as e:  # noqa: BLE001 - handed to the caller below
                box["error"] = e

        worker = threading.Thread(target=call, name="bounded-model-call", daemon=True)
        worker.start()
        worker.join(self.timeout_s)
        if worker.is_alive():
            self.waiting.append(worker)
            self.down_until = self.clock() + self.retry_after_s
            raise ModelUnavailable(f"no reply within {self.timeout_s:g} s")
        error = box.get("error")
        if error is None:
            return box["reply"]
        if isinstance(error, (UnscrubbedPrompt, KeyError)):
            raise error
        self.down_until = self.clock() + self.retry_after_s
        raise ModelUnavailable(type(error).__name__) from error


class Logged:
    def __init__(self, model: Model, log: list | None = None) -> None:
        self.model = model
        self.log: list[dict] = log if log is not None else []

    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str:
        t0 = time.perf_counter()
        ok = False
        reply = ""
        try:
            reply = self.model.complete(task, evidence_ids, prompt)
            ok = True
            return reply
        finally:
            self.log.append({"task": task, "evidence": list(evidence_ids), "prompt_chars": len(prompt),
                             "reply_chars": len(reply), "ok": ok, "ms": round((time.perf_counter() - t0) * 1000, 2)})


__all__ = ["Bounded", "Guarded", "Logged", "Model", "ModelUnavailable", "UnscrubbedPrompt"]
