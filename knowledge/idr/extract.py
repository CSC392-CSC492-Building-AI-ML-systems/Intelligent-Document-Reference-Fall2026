"""Turns a file into text for indexing (KAN-86).

Plain text, Markdown, code, config, CSV, JSON and logs are read directly.
PDF, Office files, HTML and images go through Docling, which runs locally and
OCRs pages and images that have no text layer. Docling is optional
(requirements-docling.txt): without it those files are skipped, not guessed at.
"""
import logging
from functools import cache
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

DOCLING_SUFFIXES = {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
TEXT_NAMES = {"dockerfile", "makefile", "readme", "license", "procfile", "gemfile"}
MAX_TEXT_BYTES = 5_000_000


@cache
def _converter():
    try:
        from docling.document_converter import DocumentConverter
    except ImportError:
        return None
    return DocumentConverter()


def docling_available() -> bool:
    return _converter() is not None


def extract(path: Path) -> Optional[str]:
    """The file's text (Markdown for Docling formats), or None if it can't be read as a document."""
    if path.suffix.lower() in DOCLING_SUFFIXES:
        converter = _converter()
        if converter is None:
            log.info("skipping %s: install requirements-docling.txt to read %s files", path, path.suffix)
            return None
        try:
            return converter.convert(str(path)).document.export_to_markdown()
        except Exception as exc:  # a broken PDF must not stop the whole index
            log.warning("docling could not read %s: %s", path, exc)
            return None
    if path.stat().st_size > MAX_TEXT_BYTES:
        return None
    data = path.read_bytes()
    if b"\x00" in data[:8192] and path.name.lower() not in TEXT_NAMES:
        return None  # binary
    return data.decode("utf-8", errors="replace")
