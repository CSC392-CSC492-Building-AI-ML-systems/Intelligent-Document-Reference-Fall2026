# Design: rows placed with cursor moves

Jira: [KAN-149](https://alexsworkspace-43428909.atlassian.net/browse/KAN-149) · follows [KAN-147](KAN-147-resize-redraw.md)
Code: `capture/live/text.py` (`_Terminal.move`), `capture/scrubbing/screen.py` (`_TrackingScreen.select_graphic_rendition`) · Tests: `capture/live/tests/test_resize_redraw.py` (KAN-149 section), `capture/live/tests/data/vim-resize.cast`

## Problem

vim draws many rows with absolute cursor moves (`ESC[4;1H~`) instead of newlines: the `~` rows, the status line, and the first screen (`2 ESC[2;2H ESC[K ESC[3;1H 3`). `render` dropped those moves, so the rows ran together. `2`, `3` and `4` became `234`, and the `~` rows and the status line became one line of several thousand characters. Those lines never matched vim's repaint after a resize, so every resize recorded the screen again. A real recording of vim on 80x10, resized twice, gave 3093 characters of output for a two-line file.

Importing or stopping a session with vim 9 in it also crashed. vim 9 sends `CSI > 4 ; 2 m` (xterm modifyOtherKeys) on start, pyte 0.8.2 hands it to `select_graphic_rendition` as `private`, and the method raises `TypeError`.

## Fix

* **Cursor moves on the alternate screen.** `render` tracks the cursor's row there (a clear homes it, a newline moves it down, a move sets it). A move to another row ends the current line, as a newline would. A move to column 1 of the same row is a carriage return, so the next text overwrites the row (`-- INSERT --`, then the command line). A move within the same row is ignored, as before. The main screen is unchanged.
* **Leaving or entering the alternate screen ends the line**, so `$ ` after vim exits starts its own line.
* **The scrubber's pyte screen ignores private SGR** (`CSI > … m`), which draws nothing.

The same recording now gives 1430 characters. Each text row and the status line appear once, and only the `~` rows the taller window showed for the first time are added.

## Limits

* An update to part of a row (htop's meters, top's numbers) is still appended to that row's line. Rendering alternate-screen segments with pyte would fix that.
* Trailing spaces vim draws to clear a row stay in the line. Comparison ignores whitespace, so they don't affect what a repaint hides.
