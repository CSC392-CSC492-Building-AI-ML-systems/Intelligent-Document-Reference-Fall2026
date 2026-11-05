"""Inclusion and exclusion zones: which files may be indexed (KAN-87).

One TOML file, ~/.autodocs/zones.toml by default, says which folders to index and
what to keep out:

    include = ["~/notes", "~/work/docs"]
    exclude = ["~/notes/private", "drafts", "*.tmp"]

Exclusion always wins, and the safe defaults below always apply. A pattern with no
slash matches any file or folder name. One with a slash, or starting with ~, matches
a path and everything under it. Changing the file takes effect while the server runs:
whatever is no longer covered leaves the index, along with its saved versions.
"""
import fnmatch
import logging
import os
import tomllib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Iterable

log = logging.getLogger(__name__)

DEFAULT_ZONES_FILE = Path.home() / ".autodocs" / "zones.toml"

DEFAULT_EXCLUDES = (
    # version control, dependencies and caches
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
    # credentials and keys
    ".ssh", ".gnupg", ".aws", ".azure", ".gcloud", ".kube", ".docker", ".env", ".env.*", "*.env", ".envrc",
    ".netrc", "_netrc", ".pgpass", ".npmrc", ".pypirc", ".git-credentials", "credentials", "credentials.*",
    "secrets.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.keystore", "*.jks", "*.kdbx", "id_rsa*", "id_ed25519*",
    "id_ecdsa*", "id_dsa*",
    # shell and client histories hold typed passwords
    ".bash_history", ".zsh_history", ".psql_history", ".mysql_history", ".python_history",
    # databases, including this index
    "*.db", "*.db-wal", "*.db-shm", "*.sqlite*",
)


def _norm(path) -> str:
    """A path to compare: forward slashes everywhere, and case-insensitive where the file system is."""
    return os.path.normcase(str(path)).replace("\\", "/").rstrip("/")


def is_inside(path, folder) -> bool:
    p, f = _norm(path), _norm(folder)
    return p == f or p.startswith(f + "/")


@dataclass(frozen=True)
class Zones:
    """Include is empty when only exclusions apply, as in tests and the retrieval eval."""
    include: tuple[Path, ...] = ()
    exclude: tuple[str, ...] = ()

    @classmethod
    def load(cls, config: Path = DEFAULT_ZONES_FILE, folders: Iterable[Path] = ()) -> "Zones":
        """The zones in a config file, plus any folders given directly. A missing file is an empty one."""
        data = {}
        config = Path(config)
        if config.exists():
            try:
                data = tomllib.loads(config.read_text(encoding="utf-8"))
            except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
                raise ValueError(f"{config} is not valid TOML: {exc}") from exc
        for key in ("include", "exclude"):
            value = data.get(key, [])
            if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
                raise ValueError(f"{config}: {key} must be a list of strings")
        roots = [Path(p).expanduser().resolve() for p in data.get("include", [])]
        roots += [Path(p).resolve() for p in folders]
        zones = cls(include=tuple(dict.fromkeys(roots)), exclude=tuple(data.get("exclude", [])))
        for root in zones.include:
            if zones.is_excluded(root):
                log.warning("%s is included but also excluded, so nothing in it will be indexed", root)
        return zones

    @cached_property
    def _names(self) -> tuple[str, ...]:
        return DEFAULT_EXCLUDES + tuple(p for p in self.exclude if not self._is_path_pattern(p))

    @cached_property
    def _paths(self) -> tuple[str, ...]:
        return tuple(_norm(Path(p).expanduser()) for p in self.exclude if self._is_path_pattern(p))

    @staticmethod
    def _is_path_pattern(pattern: str) -> bool:
        return "/" in pattern or "\\" in pattern or pattern.startswith("~")

    def is_excluded(self, path: Path) -> bool:
        path = Path(path)
        if any(fnmatch.fnmatch(part, pattern) for part in path.parts for pattern in self._names):
            return True
        p = _norm(path)
        return any(p == zone or p.startswith(zone + "/") or fnmatch.fnmatchcase(p, zone) for zone in self._paths)

    def covers(self, path: Path) -> bool:
        """May this file be indexed? Not if it's excluded, or outside the included folders when there are any."""
        if self.is_excluded(path):
            return False
        return not self.include or any(is_inside(path, root) for root in self.include)
