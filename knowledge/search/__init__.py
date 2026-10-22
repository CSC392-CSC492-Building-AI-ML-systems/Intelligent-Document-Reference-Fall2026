"""Group 6's shared search engine (KAN-17). See docs/KAN-17-idr.md."""
from .index import Index
from .records import SECRET_TAGS, Hit, Record

__all__ = ["SECRET_TAGS", "Hit", "Index", "Record"]
