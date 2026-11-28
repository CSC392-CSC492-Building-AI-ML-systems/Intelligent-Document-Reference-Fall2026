"""A scrub says how far it has got to whoever listens on its thread (KAN-160), and only then."""

from __future__ import annotations

import json
import threading

import pytest

from capture.scrubbing import progress, scrub_cast_text

pytest.importorskip("pyte")

ALT_ON, ALT_OFF = "\x1b[?1049h\x1b[H\x1b[2J", "\x1b[?1049l"


def _cast() -> str:
    header = {"version": 2, "width": 40, "height": 6}
    lines = [f"row {i} of a pager\r\n" for i in range(4000)]  # long enough to report part of the way through
    outputs = ["$ less log\r\n", ALT_ON, *lines, ALT_OFF, "$ "]
    events = [[round(0.01 * (k + 1), 3), "o", o] for k, o in enumerate(outputs)]
    return "\n".join(json.dumps(x) for x in [header, *events]) + "\n"


def test_a_listener_hears_the_scrub_start_go_through_the_full_screen_part_and_end():
    heard = []
    with progress.reporting(lambda stage, done, total: heard.append((stage, done, total))):
        listened = scrub_cast_text(_cast())
    stages = [s for s, _, _ in heard]
    assert stages[0] == "scrubbing" and stages[-1] == "scrubbed"
    screens = [(d, t) for s, d, t in heard if s == "screens"]
    assert len(screens) >= 3 and screens[-1][0] == screens[-1][1]  # it ends with all of it done
    assert [d for d, _ in screens] == sorted(d for d, _ in screens) and 0 < screens[1][0] < screens[1][1]
    assert listened == scrub_cast_text(_cast())  # listening changes nothing in what is scrubbed


def test_nobody_hears_a_scrub_on_another_thread_or_after_the_block():
    heard = []
    with progress.reporting(lambda *a: heard.append(a)):
        t = threading.Thread(target=scrub_cast_text, args=(_cast(),))
        t.start()
        t.join()
    scrub_cast_text(_cast())
    assert heard == [] and not progress.listening()


def test_a_listener_that_fails_never_stops_the_scrub():
    def broken(*a):
        raise RuntimeError("the page went away")

    with progress.reporting(broken):
        assert scrub_cast_text(_cast()) == scrub_cast_text(_cast())
