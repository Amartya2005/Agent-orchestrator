from __future__ import annotations

from agent_orchestrator.schemas import ProposedFileChange
from agent_orchestrator.tools.workspace import WorkspaceTools
from agent_orchestrator.verifier import VerificationRunner


def test_verifier_accepts_valid_python_proposal(settings):
    workspace = WorkspaceTools(settings.workspace_root)
    verifier = VerificationRunner(settings, workspace)
    change = ProposedFileChange(
        path="new_module.py",
        operation="create",
        content="def answer() -> int:\n    return 42\n",
        rationale="Add a simple helper.",
    )
    report = verifier.verify([change])
    assert report.status == "passed"
    assert any(
        check.name == "static:new_module.py" and check.status == "passed"
        for check in report.checks
    )


def test_verifier_rejects_invalid_python_proposal(settings):
    workspace = WorkspaceTools(settings.workspace_root)
    verifier = VerificationRunner(settings, workspace)
    change = ProposedFileChange(
        path="broken.py",
        operation="create",
        content="def broken(:\n",
        rationale="This intentionally contains a syntax error.",
    )
    report = verifier.verify([change])
    assert report.status == "failed"


def test_verifier_does_not_write_proposed_files(settings):
    workspace = WorkspaceTools(settings.workspace_root)
    verifier = VerificationRunner(settings, workspace)
    change = ProposedFileChange(
        path="proposal.txt",
        operation="create",
        content="proposal only",
        rationale="Confirm no automatic writes happen.",
    )
    report = verifier.verify([change])
    assert report.status == "passed"
    assert not (settings.workspace_root / "proposal.txt").exists()
