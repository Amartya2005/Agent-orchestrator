from __future__ import annotations

import pytest

from agent_orchestrator.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(
        workspace_root=tmp_path,
        checkpoint_db=tmp_path / ".agent-orchestrator" / "checkpoints.sqlite",
        verifier_run_ruff=False,
        verifier_run_pytest=False,
    )
