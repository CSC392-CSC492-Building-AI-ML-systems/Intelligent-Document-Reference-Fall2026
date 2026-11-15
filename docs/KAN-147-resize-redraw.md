# Design: a resize doesn't record the screen again

Jira: [KAN-147](https://alexsworkspace-43428909.atlassian.net/browse/KAN-147)
Code: `capture/live/text.py` (`render`) · Tests: `capture/live/tests/test_resize_redraw.py`

## Problem

When the terminal is resized, the kernel sends the foreground program SIGWINCH. Full-screen programs (less, man, git's pager, vim) answer by clearing the screen and drawing the whole page again at the new size. asciinema records that repaint like any other output.

`render` turned the recording into text by dropping escape codes and appending what was drawn. So each resize appended the page again: a `less app.cfg` resized twice stored its page three times in the command's `output`. Dragging a window edge sends dozens of resizes, so one page could fill the 4000-character output budget (the middle is then trimmed) and be read again by everything downstream: search, hints, tagging, post-mortems and training records.

All three places that fill `output` go through `render`, so all three had it: the live daemon (`output_between` on every hook), `stop` and `import`.

## Fix

`render` now tracks the screen being drawn:

* A clear (`ESC[2J`, `ESC[3J`, home + `ESC[J`, `ESC c`) starts a new screen, and the line it interrupts ends there (before, `:` from less's prompt was glued to the first line of the next page).
* A clear within `RESIZE_REDRAW_S` (1 s) of a resize (`r` event) is a repaint. For the next `RESIZE_REDRAW_S`, a line the repaint draws is left out when its text (whitespace removed) was already on the screen it replaces. A taller window shows lines that weren't there before, and those are kept.
* Entering or leaving the alternate screen ends a repaint.

A clear that no resize caused (`clear`, paging back in less, `watch`) is recorded as before: that screen is drawn on purpose. Output after the repaint window is recorded as before, so `cat app.cfg` after quitting less still shows the file.

Only the text in events changes. The scrubbed `.cast` still holds every repaint, so a replay looks like the session did, and the scrubber still renders full-screen programs at each size (KAN-146).

## Limits

* Programs that repaint without clearing (htop, top: they move the cursor and overwrite cells) aren't helped. Their output is already a jumble of cell updates in `render`. Rendering alternate-screen segments with pyte, as the scrubber does, would fix both, and is the next step if it matters.
* A program that takes longer than `RESIZE_REDRAW_S` to start its repaint after the resize is recorded twice, as before.
