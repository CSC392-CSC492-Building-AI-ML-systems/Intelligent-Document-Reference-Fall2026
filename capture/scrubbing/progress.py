"""How far a scrub has got, for a caller that shows it (the dashboard's upload page, KAN-160).

A long recording takes minutes to scrub, most of it in the full-screen pass (``screen.py``). The caller
sets a callback for its own thread; ``scrub_recording`` and the full-screen pass report to it:

* ``("scrubbing", None, None)`` when the scrub starts,
* ``("screens", done, total)`` while full-screen programs are rendered and checked (characters of
  full-screen output done so far, out of all of it),
* ``("merging", covers, None)`` when a full-screen segment has been checked and what was found on its screens
  is being put together (``screen._consolidate``; on screens full of identifiers, the longest part),
* ``("scrubbed", None, None)`` when every text has been rewritten.

Nothing is reported when no callback is set (the live daemon, the CLI), and a callback that raises
never stops a scrub. Only counts are reported, never recorded text.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Callable, Iterator

Callback = Callable[[str, "int | None", "int | None"], None]

_here = threading.local()


@contextmanager
def reporting(callback: Callback) -> Iterator[None]:
    """Send this thread's scrub progress to ``callback(stage, done, total)`` until the block ends."""
    before = getattr(_here, "callback", None)
    _here.callback = callback
    try:
        yield
    finally:
        _here.callback = before


def report(stage: str, done: int | None = None, total: int | None = None) -> None:
    callback = getattr(_here, "callback", None)
    if callback is None:
        return
    try:
        callback(stage, done, total)
    except Exception:  # noqa: BLE001 - showing progress must never stop a scrub
        pass


def listening() -> bool:
    """Whether anyone is listening on this thread (so a loop can skip working out what to report)."""
    return getattr(_here, "callback", None) is not None
