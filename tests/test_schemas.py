from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_orchestrator.schemas import Plan


def test_plan_rejects_duplicate_task_ids():
    with pytest.raises(ValidationError):
        Plan.model_validate(
            {
                "summary": "Duplicate IDs should be rejected.",
                "tasks": [
                    {
                        "id": "same",
                        "title": "First task",
                        "description": "First task description",
                        "acceptance_criteria": ["A testable result exists."],
                    },
                    {
                        "id": "same",
                        "title": "Second task",
                        "description": "Second task description",
                        "acceptance_criteria": ["Another result exists."],
                    },
                ],
            }
        )


def test_plan_rejects_unknown_dependencies():
    with pytest.raises(ValidationError):
        Plan.model_validate(
            {
                "summary": "Unknown dependency should be rejected.",
                "tasks": [
                    {
                        "id": "task-1",
                        "title": "First task",
                        "description": "A sufficiently detailed task description.",
                        "acceptance_criteria": ["A testable result exists."],
                        "dependencies": ["missing-task"],
                    }
                ],
            }
        )
