"""Mock, OpenAI-compatible, and Anthropic model adapters."""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent_orchestrator.config import ModelProfile
from agent_orchestrator.errors import ConfigurationError, ModelProviderError
from agent_orchestrator.models.base import ChatMessage, ModelResponse


def _read_json_response(request: Request, timeout: float) -> dict:
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except HTTPError as exc:
        # Do not include provider response bodies; they may echo sensitive request data.
        raise ModelProviderError(
            f"Model provider returned HTTP {exc.code}. Check provider configuration and quota."
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise ModelProviderError(
            f"Could not reach the model provider ({type(exc).__name__})."
        ) from exc

    try:
        decoded = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ModelProviderError("The model provider returned invalid JSON.") from exc
    if not isinstance(decoded, dict):
        raise ModelProviderError("The model provider returned an unexpected response shape.")
    return decoded


def _api_key(profile: ModelProfile, default_name: str) -> str:
    variable = profile.api_key_env or default_name
    key = os.getenv(variable)
    if not key:
        raise ConfigurationError(
            f"Missing API credential. Set the {variable} environment variable."
        )
    return key


class MockAdapter:
    """Deterministic adapter for offline development and graph testing."""

    def complete(
        self,
        messages: list[ChatMessage],
        profile: ModelProfile,
    ) -> ModelResponse:
        system_prompt = "\n".join(message.content for message in messages if message.role == "system")
        if "ROLE=PLANNER" in system_prompt:
            content = {
                "summary": "Mock plan generated to exercise the approval and orchestration flow.",
                "tasks": [
                    {
                        "id": "task-1",
                        "title": "Review the requested change",
                        "description": "Inspect the goal and identify the implementation work required.",
                        "acceptance_criteria": [
                            "The goal and repository context have been reviewed.",
                            "Implementation requirements are explicit.",
                        ],
                        "dependencies": [],
                    }
                ],
            }
        elif "ROLE=CODER" in system_prompt:
            content = {
                "summary": (
                    "Mock mode does not fabricate source-code changes. Configure an API model "
                    "profile to generate concrete proposals."
                ),
                "changes": [],
            }
        elif "ROLE=REVIEWER" in system_prompt:
            content = {
                "status": "approved",
                "summary": (
                    "The mock workflow contains no proposed file changes; this verdict only "
                    "validates graph wiring, not implementation correctness."
                ),
                "findings": [],
            }
        else:
            content = {"summary": "Mock response.", "status": "approved"}
        serialized = json.dumps(content, ensure_ascii=False)
        tokens = max(1, len(serialized) // 4)
        return ModelResponse(
            content=serialized,
            model=profile.model,
            input_tokens=0,
            output_tokens=tokens,
        )


class OpenAICompatibleAdapter:
    """Adapter for OpenAI Chat Completions-compatible endpoints."""

    def complete(
        self,
        messages: list[ChatMessage],
        profile: ModelProfile,
    ) -> ModelResponse:
        if not profile.model:
            raise ConfigurationError("Configure a model name for the OpenAI-compatible provider.")
        key = _api_key(profile, "OPENAI_API_KEY")
        base_url = (profile.base_url or "https://api.openai.com/v1").rstrip("/")
        body = {
            "model": profile.model,
            "messages": [message.model_dump() for message in messages],
            "temperature": profile.temperature,
            "max_tokens": profile.max_output_tokens,
        }
        request = Request(
            f"{base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        data = _read_json_response(request, profile.timeout_seconds)
        try:
            choice = data["choices"][0]["message"]["content"]
            if isinstance(choice, list):
                choice = "".join(
                    part.get("text", "") for part in choice if isinstance(part, dict)
                )
            if not isinstance(choice, str):
                raise TypeError("completion content is not text")
            usage = data.get("usage") or {}
            input_tokens = int(usage.get("prompt_tokens", 0))
            output_tokens = int(usage.get("completion_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelProviderError("The OpenAI-compatible response was missing completion data.") from exc
        return ModelResponse(
            content=choice,
            model=str(data.get("model") or profile.model),
            input_tokens=max(0, input_tokens),
            output_tokens=max(0, output_tokens),
        )


class AnthropicAdapter:
    """Adapter for the Anthropic Messages API."""

    def complete(
        self,
        messages: list[ChatMessage],
        profile: ModelProfile,
    ) -> ModelResponse:
        if not profile.model:
            raise ConfigurationError("Configure a model name for the Anthropic provider.")
        key = _api_key(profile, "ANTHROPIC_API_KEY")
        base_url = (profile.base_url or "https://api.anthropic.com/v1").rstrip("/")
        system_parts = [message.content for message in messages if message.role == "system"]
        conversation = [
            {"role": message.role, "content": message.content}
            for message in messages
            if message.role in {"user", "assistant"}
        ]
        body = {
            "model": profile.model,
            "max_tokens": profile.max_output_tokens,
            "temperature": profile.temperature,
            "system": "\n\n".join(system_parts),
            "messages": conversation,
        }
        request = Request(
            f"{base_url}/messages",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        data = _read_json_response(request, profile.timeout_seconds)
        try:
            blocks = data["content"]
            content = "".join(
                block.get("text", "")
                for block in blocks
                if isinstance(block, dict) and block.get("type") == "text"
            )
            usage = data.get("usage") or {}
            input_tokens = int(usage.get("input_tokens", 0))
            output_tokens = int(usage.get("output_tokens", 0))
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelProviderError("The Anthropic response was missing completion data.") from exc
        return ModelResponse(
            content=content,
            model=str(data.get("model") or profile.model),
            input_tokens=max(0, input_tokens),
            output_tokens=max(0, output_tokens),
        )
