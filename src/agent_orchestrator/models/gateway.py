"""Role-based model routing with preflight call, token, and cost limits."""

from __future__ import annotations

from collections.abc import Mapping

from agent_orchestrator.config import ModelProfile, Settings
from agent_orchestrator.errors import BudgetExceededError, ConfigurationError
from agent_orchestrator.models.adapters import (
    AnthropicAdapter,
    MockAdapter,
    OpenAICompatibleAdapter,
)
from agent_orchestrator.models.base import ChatMessage, ChatModel, ModelResponse


class ModelGateway:
    """Routes roles to configured providers without leaking credentials into state."""

    def __init__(
        self,
        settings: Settings,
        adapters: Mapping[str, ChatModel] | None = None,
    ) -> None:
        self.settings = settings
        self.adapters: dict[str, ChatModel] = dict(
            adapters
            or {
                "mock": MockAdapter(),
                "openai": OpenAICompatibleAdapter(),
                "anthropic": AnthropicAdapter(),
            }
        )

    def profile_for(self, role: str) -> ModelProfile:
        profile = self.settings.model_profiles.get(role)
        if profile is None:
            raise ConfigurationError(f"No model profile is configured for role {role!r}.")
        return profile

    def complete(
        self,
        role: str,
        messages: list[ChatMessage],
        *,
        remaining_calls: int,
        remaining_tokens: int,
        remaining_cost_usd: float | None,
    ) -> ModelResponse:
        if remaining_calls <= 0:
            raise BudgetExceededError("The run has reached its model-call limit.")
        profile = self.profile_for(role)
        adapter = self.adapters.get(profile.provider)
        if adapter is None:
            raise ConfigurationError(f"No adapter is registered for {profile.provider!r}.")

        estimated_input = max(
            1,
            sum(len(message.content) for message in messages) // 4,
        )
        estimated_tokens = estimated_input + profile.max_output_tokens
        if estimated_tokens > remaining_tokens:
            raise BudgetExceededError(
                "The next request could exceed the remaining token budget."
            )

        if (
            remaining_cost_usd is not None
            and profile.input_cost_per_million is not None
            and profile.output_cost_per_million is not None
        ):
            estimated_cost = (
                estimated_input * profile.input_cost_per_million
                + profile.max_output_tokens * profile.output_cost_per_million
            ) / 1_000_000
            if estimated_cost > remaining_cost_usd:
                raise BudgetExceededError(
                    "The next request could exceed the remaining configured cost budget."
                )

        response = adapter.complete(messages, profile)
        input_tokens = response.input_tokens or estimated_input
        output_tokens = response.output_tokens or max(1, len(response.content) // 4)
        if input_tokens + output_tokens > remaining_tokens:
            raise BudgetExceededError(
                "Provider-reported usage exceeded the remaining token budget."
            )

        cost = response.cost_usd
        if (
            cost is None
            and profile.input_cost_per_million is not None
            and profile.output_cost_per_million is not None
        ):
            cost = (
                input_tokens * profile.input_cost_per_million
                + output_tokens * profile.output_cost_per_million
            ) / 1_000_000

        return response.model_copy(
            update={
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": cost,
            }
        )
