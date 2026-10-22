"""Watches folders and re-indexes files as they change (KAN-86).

watchdog reports events on its own thread; the handler only records which
paths changed. process_due() then indexes each path once it has been quiet
for DEBOUNCE_S, because editors save through temp files and renames that fire
several events per save. All SQLite work stays on the caller's thread.
"""
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from .indexer import DocumentIndex

DEBOUNCE_S = 1.5


class _Pending(FileSystemEventHandler):
    def __init__(self):
        self.lock = threading.Lock()
        self.paths: dict[str, float] = {}  # path -> time of its last event

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.event_type in ("opened", "closed_no_write"):
            return
        with self.lock:
            for p in (event.src_path, getattr(event, "dest_path", "")):
                if p:
                    self.paths[str(p)] = time.monotonic()


class Watcher:
    def __init__(self, doc_index: DocumentIndex, folders: list[Path]):
        self.doc_index = doc_index
        self.pending = _Pending()
        self.observer = Observer()
        for folder in folders:
            self.observer.schedule(self.pending, str(folder), recursive=True)

    def start(self) -> None:
        self.observer.start()

    def stop(self) -> None:
        self.observer.stop()
        self.observer.join()

    def process_due(self, now: float = None) -> dict[str, str]:
        """Index every path that has been quiet for DEBOUNCE_S. Returns path -> outcome."""
        now = time.monotonic() if now is None else now
        with self.pending.lock:
            due = [p for p, t in self.pending.paths.items() if now - t >= DEBOUNCE_S]
            for p in due:
                del self.pending.paths[p]
        done = {}
        for p in due:
            path = Path(p)
            if path.is_dir():
                done[p] = f"scanned {sum(self.doc_index.scan(path).values())} files"
            elif path.exists():
                done[p] = self.doc_index.index_file(path)
            else:  # deleted or moved away; it may have been a file or a whole folder
                removed = self.doc_index.remove_tree(path) + self.doc_index.remove_file(path)
                done[p] = "removed" if removed else "unchanged"
        return done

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
