""".env.example must list every setting the router reads, and nothing else."""

import re
from pathlib import Path

from model_router.config import Settings

TEMPLATE = Path(__file__).resolve().parents[1] / ".env.example"
# Settings field name -> the key the template documents for it.
RENAMED = {"JEV_API_KEY": "TYPESAFE_API_KEY"}
# Read by other code, not by Settings.
EXTRA = {"ROUTER_URL"}


def documented_keys() -> set[str]:
    """Keys the template sets, including ones shown commented out (`# KEY=value`)."""
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]*)=", TEMPLATE.read_text(encoding="utf-8"), re.M))


def setting_keys() -> set[str]:
    return {RENAMED.get(name.upper(), name.upper()) for name in Settings.model_fields}


def test_every_setting_is_documented():
    assert setting_keys() - documented_keys() == set()


def test_template_has_no_unknown_keys():
    assert documented_keys() - setting_keys() - EXTRA == set()


def test_template_loads_with_private_defaults():
    s = Settings(_env_file=TEMPLATE)
    assert not s.routing_enabled and not s.cloud_allowed and not s.jev_is_remote
