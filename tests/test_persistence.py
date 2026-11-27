from __future__ import annotations

from langgraph.types import Command

from agent_orchestrator.graph import build_graph
from agent_orchestrator.models.gateway import ModelGateway
from agent_orchestrator.persistence import open_checkpointer
from agent_orchestrator.state import new_run_state


def test_sqlite_checkpoint_survives_saver_reopen(settings):
    gateway = ModelGateway(settings)
    config = {"configurable": {"thread_id": "sqlite-persistence-thread"}}
    initial = new_run_state("Inspect the repository and prepare a plan.", settings)

    with open_checkpointer(settings.checkpoint_db) as saver:
        graph = build_graph(settings, saver, gateway)
        first = graph.invoke(initial, config=config)

    assert first.get("__interrupt__")
    assert first["__interrupt__"][0].value["gate"] == "plan_approval"

    # Reopen the same database to simulate a separate CLI invocation/process.
    with open_checkpointer(settings.checkpoint_db) as saver:
        graph = build_graph(settings, saver, gateway)
        resumed = graph.invoke(
            Command(resume={"approved": True, "comment": "Continue test run."}),
            config=config,
        )

    # The deterministic mock Coder intentionally proposes no files.
    assert resumed["status"] == "no_changes"
    assert not resumed.get("__interrupt__")
