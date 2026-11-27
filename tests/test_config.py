from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_orchestrator.config import ModelProfile, Settings


def test_settings_have_safe_mock_defaults(tmp_path):
    settings = Settings(workspace_root=tmp_path)
    assert settings.max_review_iterations == 2
    assert settings.max_model_calls == 12
    assert settings.verifier_run_pytest is False
    assert all(profile.provider == "mock" for profile in settings.model_profiles.values())


def test_model_profile_requires_api_model_name():
    with pytest.raises(ValidationError):
        ModelProfile(provider="openai", model="")


def test_profile_requires_both_prices_or_neither():
    with pytest.raises(ValidationError):
        ModelProfile(
            provider="mock",
            input_cost_per_million=1.0,
            output_cost_per_million=None,
        )
