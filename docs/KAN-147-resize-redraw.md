# Design: a resize doesn't record the screen again

Jira: [KAN-147](https://alexsworkspace-43428909.atlassian.net/browse/KAN-147)
Code: `capture/live/text.py` (`render`) · Tests: `capture/live/tests/test_resize_redraw.py`

## Problem

When the terminal is resized, the kernel sends the foreground program SIGWINCH. Full-screen programs (less, man, vim, and git's pager, which is less) answer by clearing the screen and drawing the whole page again at the new size. asciinema records that repaint like any other output.

`render` turned the recording into text by dropping escape codes and appending what was drawn. So each resize appended the page again: a `less app.cfg` resized twice stored its page three times in the command's `output`. Dragging a window edge sends dozens of resizes, so one page could fill the 4000-character output budget (the middle is then trimmed) and be read again by everything downstream: search, hints, tagging, post-mortems and training records.

All three places that fill `output` go through `render`, so all three had it: the live daemon (`output_between` on every hook), `stop` and `import`.

## Fix

`render` tracks the screen being drawn:

* A clear (`ESC[2J`, `ESC[3J`, home + `ESC[J`, `ESC c`) starts a new screen, and the line it interrupts ends there (before, `:` from less's prompt was glued to the first line of the next page).
* **Alternate screen only.** less, man and vim draw on the alternate screen, and they are the programs whose SIGWINCH repaint is handled. git's default pager is the exception: see Limits. A clear on the main screen (Ctrl-L, `clear`) is followed by new output, so it is never taken as a repaint, and main-screen lines aren't kept for comparison (the main screen can hold a whole session).
* On the alternate screen, a clear within `RESIZE_REDRAW_S` (1 s) of a resize (`r` event) is a repaint if nothing was drawn between the resize and the clear (`clear; make` after a resize is a new command).
* **Whole lines, counted.** For the next `RESIZE_REDRAW_S`, a line the repaint draws is left out only when the same whole line (whitespace removed, empty lines skipped) was on the screen it replaces, and each old line hides one repainted line. A taller window shows rows that weren't there before, and those are kept, even when they repeat a line already on screen (`}`, `return 0;`, `fi`) or are a piece of a longer one.
* **Earlier screens kept for shrink-then-grow.** A repaint inside the window of the one before (dragging an edge, shrinking then growing) adds the screen it replaces to the old lines, so rows the small window hid aren't recorded again when they come back.
* **Repaints without a clear.** macOS less (668) answers a taller window by printing `...skipping...` and the page again, without clearing. On the alternate screen, the first output event within 1 s of a resize is taken as a repaint when it draws every line the screen showed again. Output that doesn't (one new row that repeats a line on screen) is new. Each line the screen showed is checked once, not counted: after `k` (scroll back) the top row is drawn again, so the screen holds it twice while the repaint draws it once.
* Entering or leaving the alternate screen ends a repaint.

A clear that no resize caused (`clear`, paging back in less, `watch`) is recorded as before: that screen is drawn on purpose. Output after the repaint window is recorded as before, so `cat app.cfg` after quitting less still shows the file.

Only the text in events changes. The scrubbed `.cast` still holds every repaint, so a replay looks like the session did, and the scrubber still renders full-screen programs at each size (KAN-146).

## Limits

* Programs that repaint without clearing by moving the cursor and overwriting cells (htop, top, and often vim) are only partly helped. Their output is a jumble of cell updates in `render`, and a line is left out only when it matches a whole old line, so status lines and partial-line updates can be recorded again. Rendering alternate-screen segments with pyte, as the scrubber does, would fix this, and is the next step if it matters.
* A no-clear repaint is recognised only when it arrives in one output event that redraws every line of the old screen. If the terminal splits it over several events, the page is recorded twice (as before the fix; nothing is lost).
* Inside a repaint window (1 s after a clear that answered a resize), a new row that repeats an old line still on the count is left out: when a program both repaints and prints new rows in that second, `render` can't tell which copy is which. Each old line hides at most one row.
* A repaint keeps the `...skipping...` notice less prints on a taller window. It is one short line.
* A program that takes longer than `RESIZE_REDRAW_S` to start its repaint after the resize is recorded twice, as before.
* A program that repaints on the main screen after a resize isn't helped. git's default pager is one: when `LESS` is unset, git runs less with `LESS=FRX`, and `-X` keeps less off the alternate screen, so resizing `git log`, `git diff` or `git show` while the pager is open records the page again. Main-screen lines aren't kept, so `render` can't tell that repaint from new output (see Alternate screen only). Running git with `LESS=FR` (or `core.pager = less -FR`) puts the pager on the alternate screen, and its repaint is then left out.
