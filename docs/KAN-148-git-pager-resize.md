# Design: git's pager repaint after a resize

Jira: [KAN-148](https://alexsworkspace-43428909.atlassian.net/browse/KAN-148) · follows [KAN-147](KAN-147-resize-redraw.md)
Code: `capture/live/text.py` (`render`, `output_between`) · Tests: `capture/live/tests/test_resize_redraw.py` (KAN-148 section), `capture/live/tests/data/git-log-resize.cast`

## Problem

When `LESS` is unset, git runs its pager as `less` with `LESS=FRX`. `-X` keeps less on the main screen, and KAN-147 only treated repaints on the alternate screen as repaints. So resizing the window while `git log`, `git diff` or `git show` was open recorded the page again: twice for a taller window, and once more for each repaint after that.

A real recording (Linux, less 590) shows what less -X sends:

* **Taller window:** `...skipping...` and the page from the top, with no clear.
* **Same height, wider:** clear screen (`ESC[H ESC[2J`) and the page.

## Fix

* **The window's height.** `render(events, rows=...)` takes the height at the start, and each resize (`r` event) updates it. `output_between` uses the last resize before the command, else the height it is given. The daemon passes the raw cast's header height, `stop` passes the session's starting size, and `import` passes the recording's header height.
* **What the window showed.** On the main screen, `render` keeps the last lines it drew (at most 500). At a resize it takes the `rows - 1` lines above the cursor's row as the old screen. Only those lines can hide repainted ones, so a repaint can't drop an older line that had scrolled off.
* **The repaint.** It's the same rule as on the alternate screen: a clear within 1 s of a resize with nothing drawn in between, or a first output event that draws every line the window showed. On the main screen the repaint is only what is drawn in the same burst as the clear (`MAIN_REPAINT_S`, 0.1 s), and a line counts as repainted only when all of it was drawn in that burst. After Ctrl-L the shell's prompt and the command typed next are new lines, even when they repeat old ones.

## Limits

* Without a known height, a main-screen repaint is recorded again, as before.
* Ctrl-L within 1 s of a resize drops a prompt line that repeats the last one on screen. It is the shell's own prompt drawn again.
* A pager whose repaint takes longer than 0.1 s to arrive after its clear is partly recorded again.
