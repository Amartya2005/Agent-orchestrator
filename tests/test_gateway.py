from __future__ import annotations

import pytest

from agent_orchestrator.errors import BudgetExceededError
from agent_orchestrator.models.base import ChatMessage, ModelResponse
from agent_orchestrator.models.gateway import ModelGateway


class EchoAdapter:
    def complete(self, messages, profile):
        return ModelResponse(
            content="{}",
            model=profile.model,
            input_tokens=10,
            output_tokens=5,
        )


def test_gateway_routes_role_to_registered_adapter(settings):
    gateway = ModelGateway(settings, adapters={"mock": EchoAdapter()})
    response = gateway.complete(
        "planner",
        [ChatMessage(role="user", content="Plan a small change.")],
        remaining_calls=2,
        remaining_tokens=10000,
        remaining_cost_usd=None,
    )
    assert response.content == "{}"
    assert response.total_tokens == 15


def test_gateway_enforces_model_call_limit(settings):
    gateway = ModelGateway(settings, adapters={"mock": EchoAdapter()})
    with pytest.raises(BudgetExceededError):
        gateway.complete(
            "planner",
            [ChatMessage(role="user", content="Plan a small change.")],
            remaining_calls=0,
            remaining_tokens=10000,
            remaining_cost_usd=None,
        )


def test_gateway_enforces_token_preflight_limit(settings):
    gateway = ModelGateway(settings, adapters={"mock": EchoAdapter()})
    with pytest.raises(BudgetExceededError):
        gateway.complete(
            "planner",
            [ChatMessage(role="user", content="x")],
            remaining_calls=2,
            remaining_tokens=1,
            remaining_cost_usd=None,
        )
