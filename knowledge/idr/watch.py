"""Watches folders and re-indexes files as they change (KAN-86, KAN-87).

watchdog reports events on its own thread; the handler only records which
paths changed. process_due() then indexes each path once it has been quiet
for DEBOUNCE_S, because editors save through temp files and renames that fire
several events per save. All SQLite work stays on the caller's thread.

It also watches the zones file: when that changes, whatever the new zones no
longer cover leaves the index right away, and new folders are scanned and watched.
"""
import logging
import os
import threading
import time
from pathlib import Path
from typing import Iterable, Optional

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from .indexer import DocumentIndex
from .zones import Zones

log = logging.getLogger(__name__)

DEBOUNCE_S = 1.5


class _Pending(FileSystemEventHandler):
    def __init__(self):
        self.lock = threading.Lock()
        self.paths: dict[str, float] = {}  # path -> time of its last event

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.event_type in ("opened", "closed_no_write"):
            return
        if event.is_directory and event.event_type in ("modified", "closed"):
            return  # a folder is "modified" whenever a file in it changes, and that file has its own event
        with self.lock:
            for p in (event.src_path, getattr(event, "dest_path", "")):
                if p:
                    self.paths[str(p)] = time.monotonic()


class Watcher:
    def __init__(self, doc_index: DocumentIndex, folders: Optional[Iterable[Path]] = None,
                 zones_file: Optional[Path] = None, extra_folders: Iterable[Path] = ()):
        """Watches folders, or the included folders of doc_index's zones. extra_folders were given on the command
        line, so they stay included when zones_file is reloaded."""
        self.doc_index = doc_index
        self.pending = _Pending()
        self.observer = Observer()
        self.watches: dict[Path, object] = {}
        self.zones_file = Path(zones_file) if zones_file else None
        self.extra_folders = tuple(extra_folders)
        self.zones_stamp = self._stamp()
        for folder in (doc_index.zones.include if folders is None else folders):
            self._watch(Path(folder))

    def _stamp(self) -> Optional[int]:
        try:
            return os.stat(self.zones_file).st_mtime_ns if self.zones_file else None
        except OSError:
            return None

    def _watch(self, folder: Path) -> None:
        if not folder.is_dir():
            log.warning("not watching %s: no such folder", folder)
        elif folder not in self.watches:
            self.watches[folder] = self.observer.schedule(self.pending, str(folder), recursive=True)

    def start(self) -> None:
        if not self.observer.is_alive():
            self.observer.start()

    def stop(self) -> None:
        self.observer.stop()
        self.observer.join()

    def reload_zones(self) -> Optional[Zones]:
        """If the zones file changed, apply it and return the new zones. A file that can't be parsed, say one
        saved halfway, leaves the current zones in place."""
        stamp = self._stamp()
        if stamp == self.zones_stamp or stamp is None:
            return None
        self.zones_stamp = stamp
        try:
            zones = Zones.load(self.zones_file, self.extra_folders)
        except ValueError as exc:
            log.warning("keeping the current zones: %s", exc)
            return None
        removed = self.doc_index.apply_zones(zones)
        for folder, watch in list(self.watches.items()):
            if folder not in zones.include:
                self.observer.unschedule(watch)
                del self.watches[folder]
        for folder in zones.include:
            self._watch(folder)
            self.doc_index.scan(folder)  # new folders, and anything an old exclusion was hiding
        log.info("zones changed: %d files left the index", removed)
        return zones

    def process_due(self, now: float = None) -> dict[str, str]:
        """Index every path that has been quiet for DEBOUNCE_S. Returns path -> outcome."""
        self.reload_zones()
        now = time.monotonic() if now is None else now
        with self.pending.lock:
            due = [p for p, t in self.pending.paths.items() if now - t >= DEBOUNCE_S]
            for p in due:
                del self.pending.paths[p]
        done = {}
        for p in due:
            try:
                done[p] = self._process(Path(p))
            except Exception:  # whatever one file does, the watcher keeps going
                log.exception("could not process %s", p)
                done[p] = "error"
        return done

    def _process(self, path: Path) -> str:
        if path.is_dir():
            return f"scanned {sum(self.doc_index.scan(path).values())} files"
        if path.exists():
            return self.doc_index.index_file(path)
        # deleted or moved away; it may have been a file or a whole folder
        removed = self.doc_index.remove_tree(path) + self.doc_index.remove_file(path)
        return "removed" if removed else "unchanged"

    def run_forever(self, poll_s: float = 0.25, on_change=None) -> None:
        self.start()
        try:
            while True:
                for path, outcome in self.process_due().items():
                    if on_change:
                        on_change(path, outcome)
                time.sleep(poll_s)
        finally:
            self.stop()
