from __future__ import annotations

import json

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent_orchestrator.graph import build_graph
from agent_orchestrator.models.base import ModelResponse
from agent_orchestrator.models.gateway import ModelGateway
from agent_orchestrator.state import new_run_state


class ScriptedAdapter:
    def __init__(self):
        self.calls = []

    def complete(self, messages, profile):
        system = messages[0].content
        user = messages[1].content
        self.calls.append((system, user))
        if "ROLE=PLANNER" in system:
            payload = {
                "summary": "Create a small, self-contained helper.",
                "tasks": [
                    {
                        "id": "task-1",
                        "title": "Add the helper",
                        "description": "Create a Python module containing an answer function.",
                        "acceptance_criteria": [
                            "The module parses as valid Python.",
                            "The helper returns the expected integer.",
                        ],
                        "dependencies": [],
                    }
                ],
            }
        elif "ROLE=CODER" in system:
            payload = {
                "summary": "Propose a small Python helper module.",
                "changes": [
                    {
                        "path": "generated_helper.py",
                        "operation": "create",
                        "content": "def answer() -> int:\n    return 42\n",
                        "rationale": "Implements the approved helper task.",
                    }
                ],
            }
        elif "ROLE=REVIEWER" in system:
            payload = {
                "status": "approved",
                "summary": "The proposed helper meets the plan and is syntactically valid.",
                "findings": [],
            }
        else:
            payload = {"status": "approved", "summary": "No additional work."}
        return ModelResponse(
            content=json.dumps(payload),
            model=profile.model,
            input_tokens=20,
            output_tokens=30,
        )


def test_graph_pauses_for_both_approvals_and_never_writes(settings):
    adapter = ScriptedAdapter()
    gateway = ModelGateway(settings, adapters={"mock": adapter})
    graph = build_graph(settings, InMemorySaver(), gateway)
    config = {"configurable": {"thread_id": "integration-thread"}}
    initial = new_run_state("Add a helper that returns 42.", settings)

    first = graph.invoke(initial, config=config)
    assert first.get("__interrupt__")
    assert first["__interrupt__"][0].value["gate"] == "plan_approval"

    second = graph.invoke(
        Command(resume={"approved": True, "comment": "Plan accepted."}),
        config=config,
    )
    assert second.get("__interrupt__")
    assert second["__interrupt__"][0].value["gate"] == "final_approval"
    assert second["status"] == "verification_passed"
    assert second["proposed_changes"][0]["path"] == "generated_helper.py"
    assert not (settings.workspace_root / "generated_helper.py").exists()

    final = graph.invoke(
        Command(resume={"approved": True, "comment": "Proposal accepted."}),
        config=config,
    )
    assert final["status"] == "ready_for_human_application"
    assert not (settings.workspace_root / "generated_helper.py").exists()

    reviewer_calls = [call for call in adapter.calls if "ROLE=REVIEWER" in call[0]]
    assert len(reviewer_calls) == 1
    assert "ROLE=CODER" not in reviewer_calls[0][1]


def test_rejecting_plan_stops_before_coder(settings):
    adapter = ScriptedAdapter()
    gateway = ModelGateway(settings, adapters={"mock": adapter})
    graph = build_graph(settings, InMemorySaver(), gateway)
    config = {"configurable": {"thread_id": "rejected-plan-thread"}}
    initial = new_run_state("Add a helper.", settings)

    graph.invoke(initial, config=config)
    final = graph.invoke(
        Command(resume={"approved": False, "comment": "Plan needs changes."}),
        config=config,
    )
    assert final["status"] == "rejected"
    assert not any("ROLE=CODER" in system for system, _ in adapter.calls)
