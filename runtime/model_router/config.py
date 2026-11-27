"""Router settings, read from the environment (or a .env file)."""

from urllib.parse import urlparse

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def is_local_url(url: str) -> bool:
    """True when the URL points at this machine."""
    host = (urlparse(url).hostname or "").lower()
    return host in _LOCAL_HOSTS or host.startswith("127.")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The routing flag. Off: every request is served locally and Jev is never called.
    routing_enabled: bool = False
    # Cloud approval, mirroring the "Local only (default)" cloud policy in the settings screen.
    cloud_allowed: bool = False
    # A dedicated cloud-only router refuses requests that cannot use the cloud.
    cloud_only: bool = False
    # Which caller-declared tasks the approval covers: "*" for all, or a comma-separated list
    # such as "summarize,generate_artifact" (the "Allow cloud for summaries" setting).
    cloud_tasks: str = "*"

    # Jev classifier. Defaults to a local Jev-compatible server: Laya, which scripts/start-demo.ps1 and
    # HANDOVER.md start on 11436 (docs/KAN-133-settings-and-ports.md has every port).
    jev_base_url: str = "http://localhost:11436"
    jev_api_key: SecretStr = Field(
        default=SecretStr("local"), validation_alias=AliasChoices("jev_api_key", "typesafe_api_key")
    )
    # Laya reads a Jev id such as "jev-latest" as "let the router choose" (laya.serve._resolve_model in
    # laya 0.4.13 and 0.4.31), so this one default works for Laya and for hosted Jev.
    jev_model: str = "jev-latest"
    jev_timeout_s: float = 2.0
    # Off by default because Laya can't read zstd request bodies: it has no request decompression, and
    # typesafe-sdk zstd-compresses bodies of 1 KB or more whenever zstd is available (Python 3.14+, or
    # the sdk's zstd extra). Hosted Jev accepts them: set JEV_COMPRESSION=true there.
    jev_compression: bool = False
    # Sending prompts to a non-local Jev endpoint (e.g. api.typesafe.ai) must be opted into.
    jev_allow_remote: bool = False
    # Max characters of conversation sent to the classifier (taken from the end).
    jev_max_chars: int = 8000

    # Local model: any OpenAI-compatible server (llama.cpp, Ollama, vLLM).
    local_base_url: str = "http://localhost:8080/v1"
    local_model: str = "phi-4-q4_k_m"
    local_api_key: SecretStr | None = None
    local_timeout_s: float = 300.0

    # Cloud model: any OpenAI-compatible endpoint.
    cloud_base_url: str = ""
    cloud_model: str = ""
    cloud_api_key: SecretStr | None = None
    cloud_timeout_s: float = 60.0

    # Policy thresholds (tunable against the benchmark).
    complexity_threshold: float = 1.3  # complexity score (0-2) at or above this goes to cloud
    confidence_floor: float = 0.6  # complexity confidence below this escalates to cloud
    sensitive_gate: float = 0.5  # sensitive noul at or above this forces local

    decision_log_path: str = "logs/decisions.jsonl"

    # Names to hide wherever they appear in text that leaves the machine (customer, project or
    # person names), comma-separated. Capture's scrubber finds secrets, hosts and users itself.
    scrub_extra_terms: str = ""

    @property
    def jev_is_remote(self) -> bool:
        return not is_local_url(self.jev_base_url)

    def cloud_task_approved(self, task: str | None) -> bool:
        tasks = {t.strip() for t in self.cloud_tasks.split(",") if t.strip()}
        return "*" in tasks or (task is not None and task in tasks)

    @property
    def scrub_terms(self) -> list[str]:
        return [t.strip() for t in self.scrub_extra_terms.split(",") if t.strip()]

    @property
    def cloud_configured(self) -> bool:
        return bool(self.cloud_base_url and self.cloud_model)

    @model_validator(mode="after")
    def _check(self) -> "Settings":
        if self.jev_is_remote and not self.jev_allow_remote:
            raise ValueError(
                f"JEV_BASE_URL={self.jev_base_url} is not local; set JEV_ALLOW_REMOTE=true to send "
                "(scrubbed) prompts off-machine for classification."
            )
        if self.cloud_allowed and not self.cloud_configured:
            raise ValueError("CLOUD_ALLOWED=true requires CLOUD_BASE_URL and CLOUD_MODEL.")
        if not 0 <= self.complexity_threshold <= 2:
            raise ValueError("complexity_threshold must be within 0..2")
        for name in ("confidence_floor", "sensitive_gate"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be within 0..1")
        return self
