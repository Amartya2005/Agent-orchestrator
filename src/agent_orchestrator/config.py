"""Typed runtime settings and environment-variable loading."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from agent_orchestrator.errors import ConfigurationError

ProviderName = Literal["mock", "openai", "anthropic"]


class ModelProfile(BaseModel):
    """Provider configuration for one agent role."""

    model_config = ConfigDict(extra="forbid")

    provider: ProviderName = "mock"
    model: str = "mock"
    base_url: str | None = None
    api_key_env: str | None = None
    temperature: float = Field(default=0.1, ge=0, le=2)
    max_output_tokens: int = Field(default=3000, ge=1, le=32000)
    input_cost_per_million: float | None = Field(default=None, ge=0)
    output_cost_per_million: float | None = Field(default=None, ge=0)
    timeout_seconds: float = Field(default=60, gt=0, le=300)

    @model_validator(mode="after")
    def validate_provider_fields(self) -> ModelProfile:
        if self.provider in {"openai", "anthropic"} and not self.model.strip():
            raise ValueError("An API model name is required for non-mock providers.")
        if (
            (self.input_cost_per_million is None)
            != (self.output_cost_per_million is None)
        ):
            raise ValueError("Configure both input and output prices, or neither.")
        return self


def _default_profiles() -> dict[str, ModelProfile]:
    roles = ("orchestrator", "planner", "coder", "reviewer", "verifier")
    return {role: ModelProfile(model=f"mock-{role}") for role in roles}


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"{name} must be a boolean value.")


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer.") from exc


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number.") from exc


class Settings(BaseModel):
    """Application configuration. No secret values are stored in this model."""

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    workspace_root: Path = Field(default_factory=Path.cwd)
    checkpoint_db: Path = Path(".agent-orchestrator/checkpoints.sqlite")
    max_review_iterations: int = Field(default=2, ge=0, le=5)
    max_model_calls: int = Field(default=12, ge=1, le=100)
    max_total_tokens: int = Field(default=50000, ge=100, le=2_000_000)
    max_run_cost_usd: float = Field(default=5.0, ge=0)
    max_workspace_files: int = Field(default=2000, ge=1, le=20000)
    max_file_bytes: int = Field(default=1_000_000, ge=1024, le=20_000_000)
    max_context_chars: int = Field(default=30000, ge=1000, le=200000)
    verifier_run_ruff: bool = True
    verifier_run_pytest: bool = False
    verifier_timeout_seconds: int = Field(default=90, ge=1, le=600)
    model_profiles: dict[str, ModelProfile] = Field(default_factory=_default_profiles)

    @field_validator("workspace_root", "checkpoint_db")
    @classmethod
    def expand_path(cls, value: Path) -> Path:
        return value.expanduser()

    @classmethod
    def from_env(cls, workspace_override: Path | None = None) -> Settings:
        """Load a local .env file, then build settings from ORCH_* variables.

        Existing process environment variables take precedence. API key values
        are never copied into Settings; profiles store only the key variable name.
        """
        load_dotenv(override=False)
        profiles: dict[str, ModelProfile] = {}
        global_provider = os.getenv(
            "ORCH_MODEL_PROVIDER",
            os.getenv("ORCH_MODEL_MODE", "mock"),
        ).strip().lower()
        try:
            for role in ("orchestrator", "planner", "coder", "reviewer", "verifier"):
                prefix = f"ORCH_{role.upper()}_"
                provider = os.getenv(f"{prefix}PROVIDER", global_provider).strip().lower()
                default_key_env = {
                    "openai": "OPENAI_API_KEY",
                    "anthropic": "ANTHROPIC_API_KEY",
                }.get(provider)
                model = os.getenv(f"{prefix}MODEL")
                if model is None:
                    model = f"mock-{role}" if provider == "mock" else ""
                cost_in = os.getenv(f"{prefix}INPUT_COST_PER_MILLION")
                cost_out = os.getenv(f"{prefix}OUTPUT_COST_PER_MILLION")
                profiles[role] = ModelProfile(
                    provider=provider,
                    model=model,
                    base_url=os.getenv(f"{prefix}BASE_URL"),
                    api_key_env=os.getenv(f"{prefix}API_KEY_ENV", default_key_env),
                    temperature=_env_float(f"{prefix}TEMPERATURE", 0.1),
                    max_output_tokens=_env_int(f"{prefix}MAX_OUTPUT_TOKENS", 3000),
                    input_cost_per_million=(
                        float(cost_in) if cost_in is not None else None
                    ),
                    output_cost_per_million=(
                        float(cost_out) if cost_out is not None else None
                    ),
                    timeout_seconds=_env_float(f"{prefix}TIMEOUT_SECONDS", 60),
                )

            return cls(
                workspace_root=workspace_override
                or Path(os.getenv("ORCH_WORKSPACE_ROOT", Path.cwd())),
                checkpoint_db=Path(
                    os.getenv(
                        "ORCH_CHECKPOINT_DB",
                        ".agent-orchestrator/checkpoints.sqlite",
                    )
                ),
                max_review_iterations=_env_int("ORCH_MAX_REVIEW_ITERATIONS", 2),
                max_model_calls=_env_int("ORCH_MAX_MODEL_CALLS", 12),
                max_total_tokens=_env_int("ORCH_MAX_TOTAL_TOKENS", 50000),
                max_run_cost_usd=_env_float("ORCH_MAX_RUN_COST_USD", 5.0),
                max_workspace_files=_env_int("ORCH_MAX_WORKSPACE_FILES", 2000),
                max_file_bytes=_env_int("ORCH_MAX_FILE_BYTES", 1_000_000),
                max_context_chars=_env_int("ORCH_MAX_CONTEXT_CHARS", 30000),
                verifier_run_ruff=_env_bool("ORCH_VERIFIER_RUN_RUFF", True),
                verifier_run_pytest=_env_bool("ORCH_VERIFIER_RUN_PYTEST", False),
                verifier_timeout_seconds=_env_int("ORCH_VERIFIER_TIMEOUT_SECONDS", 90),
                model_profiles=profiles,
            )
        except (ValueError, ValidationError) as exc:
            raise ConfigurationError(f"Invalid orchestrator settings: {exc}") from exc
