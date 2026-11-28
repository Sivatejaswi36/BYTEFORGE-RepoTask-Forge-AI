"""Provider-independent LLM integration layer with timeout, retry, and Pydantic validation."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import AppConfig
from app.core.errors import (
    AIConfigurationError,
    AIProviderResponseError,
    AIProviderTimeoutError,
)
from app.core.logging import get_logger
from app.services.interfaces import LLMProviderProtocol

logger = get_logger("llm_provider")

TModel = TypeVar("TModel", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
SUPPORTED_PROVIDERS = frozenset({"openai", "openai_compatible", "anthropic", "gemini"})


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from raw LLM text, stripping optional markdown fences."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise AIProviderResponseError(
            "Model returned an empty response instead of a JSON object.",
            error_code="AI_EMPTY_RESPONSE",
        )

    cleaned = raw_text.strip()
    fence_match = _CODE_FENCE_RE.match(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise AIProviderResponseError(
            f"Model response is not valid JSON: {exc.msg}",
            error_code="AI_MALFORMED_RESPONSE",
            details={"line": exc.lineno, "col": exc.colno},
        ) from exc

    if not isinstance(parsed, dict):
        raise AIProviderResponseError(
            f"Expected a top-level JSON object from model, got {type(parsed).__name__}.",
            error_code="AI_MALFORMED_RESPONSE",
        )
    return parsed


async def generate_validated_model(
    provider: LLMProviderProtocol,
    *,
    system_prompt: str,
    user_prompt: str,
    response_model: type[TModel],
) -> TModel:
    """Invoke an LLMProviderProtocol and strictly validate the response via Pydantic."""
    raw_payload = await provider.generate_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema_name=response_model.__name__,
    )
    if not isinstance(raw_payload, dict):
        raise AIProviderResponseError(
            f"Provider returned {type(raw_payload).__name__} instead of dict.",
            error_code="AI_MALFORMED_RESPONSE",
        )
    try:
        return response_model.model_validate(raw_payload)
    except ValidationError as exc:
        raise AIProviderResponseError(
            f"Model output failed {response_model.__name__} schema validation.",
            error_code="AI_SCHEMA_VALIDATION_FAILED",
            details={"errors": json.loads(exc.json())},
        ) from exc


class BaseHTTPJSONProvider:
    """Shared HTTP transport with timeout, bounded exponential backoff retries, and secret safety."""

    provider_name: str

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._model = config.llm_model.strip()
        self._api_key = config.llm_api_key.strip()
        self._base_url = config.llm_base_url.rstrip("/")

    @property
    def model_identifier(self) -> str:
        return f"{self.provider_name}:{self._model}"

    async def _post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        timeout = httpx.Timeout(self.config.llm_timeout_seconds)
        max_attempts = max(1, self.config.llm_max_retries + 1)
        last_exc: Exception | None = None

        async with httpx.AsyncClient(timeout=timeout) as client:
            for attempt in range(1, max_attempts + 1):
                try:
                    response = await client.post(url, headers=headers, json=payload)
                except httpx.TimeoutException as exc:
                    last_exc = exc
                    logger.warning(
                        "LLM timeout provider=%s model=%s attempt=%d/%d",
                        self.provider_name,
                        self._model,
                        attempt,
                        max_attempts,
                    )
                    if attempt < max_attempts:
                        await asyncio.sleep(0.25 * (2 ** (attempt - 1)))
                        continue
                    raise AIProviderTimeoutError(
                        f"LLM provider '{self.provider_name}' timed out after {self.config.llm_timeout_seconds}s.",
                        details={"provider": self.provider_name, "attempts": attempt},
                    ) from exc
                except httpx.RequestError as exc:
                    last_exc = exc
                    logger.warning(
                        "LLM transport error provider=%s attempt=%d/%d: %s",
                        self.provider_name,
                        attempt,
                        max_attempts,
                        type(exc).__name__,
                    )
                    if attempt < max_attempts:
                        await asyncio.sleep(0.25 * (2 ** (attempt - 1)))
                        continue
                    raise AIProviderResponseError(
                        f"Failed to reach LLM provider '{self.provider_name}': {type(exc).__name__}",
                        error_code="AI_PROVIDER_UNREACHABLE",
                        details={"provider": self.provider_name},
                    ) from exc

                if response.status_code in _RETRYABLE_STATUS_CODES and attempt < max_attempts:
                    await asyncio.sleep(0.25 * (2 ** (attempt - 1)))
                    continue

                if response.status_code >= 400:
                    raise AIProviderResponseError(
                        f"LLM provider '{self.provider_name}' returned HTTP {response.status_code}.",
                        error_code="AI_PROVIDER_HTTP_ERROR",
                        details={"provider": self.provider_name, "status_code": response.status_code},
                    )

                try:
                    data = response.json()
                except ValueError as exc:
                    raise AIProviderResponseError(
                        f"LLM provider '{self.provider_name}' returned non-JSON HTTP body.",
                        error_code="AI_MALFORMED_RESPONSE",
                    ) from exc

                if not isinstance(data, dict):
                    raise AIProviderResponseError(
                        "LLM HTTP response payload must be a JSON object.",
                        error_code="AI_MALFORMED_RESPONSE",
                    )
                return data

        raise AIProviderResponseError(
            f"LLM provider '{self.provider_name}' failed unexpectedly: {last_exc}",
            error_code="AI_PROVIDER_ERROR",
        )


class OpenAICompatibleProvider(BaseHTTPJSONProvider):
    """Adapter for OpenAI and OpenAI-compatible /v1/chat/completions JSON endpoints."""

    provider_name = "openai"

    def __init__(self, config: AppConfig) -> None:
        super().__init__(config)
        self.provider_name = config.llm_provider.strip().lower() or "openai"

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
    ) -> dict[str, Any]:
        base = self._base_url or "https://api.openai.com/v1"
        url = f"{base}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": f"{system_prompt}\nReturn strictly valid JSON for {schema_name}."},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = await self._post_json(url=url, headers=headers, payload=payload)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderResponseError(
                "OpenAI-compatible response missing choices[0].message.content.",
                error_code="AI_INCOMPLETE_RESPONSE",
            ) from exc
        return extract_json_object(content)


class AnthropicProvider(BaseHTTPJSONProvider):
    """Adapter for Anthropic /v1/messages JSON completion endpoints."""

    provider_name = "anthropic"

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
    ) -> dict[str, Any]:
        base = self._base_url or "https://api.anthropic.com"
        url = f"{base}/v1/messages"
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "max_tokens": 4096,
            "temperature": 0.2,
            "system": f"{system_prompt}\nOutput strictly a raw JSON object matching {schema_name}.",
            "messages": [{"role": "user", "content": user_prompt}],
        }
        data = await self._post_json(url=url, headers=headers, payload=payload)
        try:
            blocks = data["content"]
            text = "".join(
                block.get("text", "") for block in blocks if isinstance(block, dict) and block.get("type") == "text"
            )
        except (KeyError, TypeError) as exc:
            raise AIProviderResponseError(
                "Anthropic response missing text content blocks.",
                error_code="AI_INCOMPLETE_RESPONSE",
            ) from exc
        return extract_json_object(text)


class GeminiProvider(BaseHTTPJSONProvider):
    """Adapter for Google Gemini generateContent JSON endpoints."""

    provider_name = "gemini"

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
    ) -> dict[str, Any]:
        base = self._base_url or "https://generativelanguage.googleapis.com"
        url = f"{base}/v1beta/models/{self._model}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "system_instruction": {
                "parts": [{"text": f"{system_prompt}\nReturn strictly valid JSON for {schema_name}."}]
            },
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        data = await self._post_json(url=url, headers=headers, payload=payload)
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderResponseError(
                "Gemini response missing candidates[0].content.parts[0].text.",
                error_code="AI_INCOMPLETE_RESPONSE",
            ) from exc
        return extract_json_object(text)


def build_llm_provider(config: AppConfig) -> LLMProviderProtocol:
    """Instantiate the configured external LLM provider or fail loudly if unconfigured."""
    provider_name = config.llm_provider.strip().lower()
    if not provider_name or provider_name == "unconfigured":
        raise AIConfigurationError(
            "No LLM provider is configured. Set LLM_PROVIDER, LLM_MODEL, and LLM_API_KEY in the environment.",
            details={"llm_provider": config.llm_provider},
        )
    if provider_name not in SUPPORTED_PROVIDERS:
        raise AIConfigurationError(
            f"Unsupported LLM_PROVIDER {provider_name!r}. Supported: {sorted(SUPPORTED_PROVIDERS)}.",
            error_code="UNSUPPORTED_LLM_PROVIDER",
            details={"llm_provider": provider_name},
        )
    if not config.llm_model.strip():
        raise AIConfigurationError(
            "LLM_MODEL is required when an LLM provider is enabled.",
            details={"llm_provider": provider_name},
        )
    if not config.llm_api_key.strip():
        raise AIConfigurationError(
            "LLM_API_KEY is missing. Configure a valid API key via environment variables.",
            details={"llm_provider": provider_name, "llm_model": config.llm_model},
        )

    if provider_name in {"openai", "openai_compatible"}:
        return OpenAICompatibleProvider(config)
    if provider_name == "anthropic":
        return AnthropicProvider(config)
    return GeminiProvider(config)
