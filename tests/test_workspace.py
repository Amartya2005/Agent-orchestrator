from __future__ import annotations

import pytest

from agent_orchestrator.errors import UnsafePathError
from agent_orchestrator.tools.workspace import WorkspaceTools


def test_workspace_snapshot_excludes_environment_files(tmp_path):
    (tmp_path / "README.md").write_text("# Safe project", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=do-not-read", encoding="utf-8")
    tools = WorkspaceTools(tmp_path)
    snapshot = tools.snapshot()
    assert "README.md" in snapshot
    assert ".env" not in snapshot
    assert "do-not-read" not in snapshot


@pytest.mark.parametrize(
    "path",
    ["../outside.txt", "/etc/passwd", ".env", "src/.env.production", ".git/config"],
)
def test_workspace_rejects_unsafe_paths(tmp_path, path):
    tools = WorkspaceTools(tmp_path)
    with pytest.raises(UnsafePathError):
        tools.validate_relative_path(path)


def test_workspace_reads_regular_relative_file(tmp_path):
    (tmp_path / "notes.txt").write_text("visible text", encoding="utf-8")
    tools = WorkspaceTools(tmp_path)
    assert tools.read_text("notes.txt") == "visible text"
