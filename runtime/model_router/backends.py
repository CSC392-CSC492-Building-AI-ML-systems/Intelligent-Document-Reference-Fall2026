"""OpenAI-compatible chat backends (llama.cpp, Ollama, vLLM, or any cloud provider)."""

from typing import Any

import httpx
from pydantic import SecretStr


class BackendError(RuntimeError):
    pass


class ChatBackend:
    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: SecretStr | None = None,
        timeout_s: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self._openai_astra = (
            base_url.rstrip("/") == "https://api.openai.com/v1"
            and (model == "gpt-6.2-astra" or model.startswith("gpt-6.2-astra-"))
        )
        headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"} if api_key else {}
        self._client = httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport)

    def complete(self, messages: list[dict[str, Any]], params: dict[str, Any] | None = None) -> dict[str, Any]:
        """POST /chat/completions with this backend's model. Raises BackendError on any failure."""
        payload = {**(params or {}), "model": self.model, "messages": messages, "stream": False}
        if self._openai_astra:
            payload.pop("temperature", None)
            payload.pop("seed", None)
            max_tokens = payload.pop("max_tokens", None)
            if max_tokens is not None:
                if isinstance(max_tokens, int) and max_tokens > 0:
                    max_tokens = max(2048, max_tokens)
                payload.setdefault("max_completion_tokens", max_tokens)
            payload.setdefault("reasoning_effort", "low")
        try:
            response = self._client.post("/chat/completions", json=payload)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise BackendError(f"{self.name} backend failed: {type(error).__name__}: {error}") from error

    def close(self) -> None:
        self._client.close()
