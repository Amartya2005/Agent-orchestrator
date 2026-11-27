"""Provider-neutral model request and response contracts."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from agent_orchestrator.config import ModelProfile

MessageRole = Literal["system", "user", "assistant"]


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: MessageRole
    content: str


class ModelResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str
    model: str
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class ChatModel(Protocol):
    """Interface implemented by all provider adapters."""

    def complete(
        self,
        messages: list[ChatMessage],
        profile: ModelProfile,
    ) -> ModelResponse:
        """Return one completion for the supplied conversation."""
