import pytest
from pydantic import ValidationError

from model_router.config import Settings, is_local_url


def test_defaults_are_private():
    s = Settings()
    assert s.routing_enabled is False and s.cloud_allowed is False and not s.jev_is_remote


def test_remote_jev_requires_opt_in():
    with pytest.raises(ValidationError, match="JEV_ALLOW_REMOTE"):
        Settings(jev_base_url="https://api.typesafe.ai")
    assert Settings(jev_base_url="https://api.typesafe.ai", jev_allow_remote=True).jev_is_remote


def test_cloud_allowed_requires_cloud_config():
    with pytest.raises(ValidationError, match="CLOUD_BASE_URL"):
        Settings(cloud_allowed=True)


def test_flag_from_env(monkeypatch):
    monkeypatch.setenv("ROUTING_ENABLED", "true")
    monkeypatch.setenv("TYPESAFE_API_KEY", "ts_test_abc")
    s = Settings()
    assert s.routing_enabled and s.jev_api_key.get_secret_value() == "ts_test_abc"


@pytest.mark.parametrize("url, local", [("http://localhost:11435", True), ("http://127.0.0.1:1", True),
                                        ("https://api.typesafe.ai", False), ("http://10.0.0.5:11435", False)])
def test_is_local_url(url, local):
    assert is_local_url(url) is local
