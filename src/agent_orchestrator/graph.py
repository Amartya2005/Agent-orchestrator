"""LangGraph StateGraph construction with every worker returning to the Supervisor."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from agent_orchestrator.agents.nodes import AgentServices, build_nodes, route_from_orchestrator
from agent_orchestrator.config import Settings
from agent_orchestrator.models.gateway import ModelGateway
from agent_orchestrator.state import AgentState
from agent_orchestrator.tools.workspace import WorkspaceTools
from agent_orchestrator.verifier import VerificationRunner


def build_graph(settings: Settings, checkpointer: Any, gateway: ModelGateway | None = None):
    """Compile the workflow with an injected LangGraph checkpointer."""
    workspace = WorkspaceTools(
        settings.workspace_root,
        max_files=settings.max_workspace_files,
        max_file_bytes=settings.max_file_bytes,
        max_context_chars=settings.max_context_chars,
    )
    services = AgentServices(
        settings=settings,
        gateway=gateway or ModelGateway(settings),
        workspace=workspace,
        verifier=VerificationRunner(settings, workspace),
    )
    nodes = build_nodes(services)
    workflow = StateGraph(AgentState)

    for name, node in nodes.items():
        workflow.add_node(name, node)

    workflow.add_edge(START, "orchestrator")
    workflow.add_conditional_edges(
        "orchestrator",
        route_from_orchestrator,
        {
            "planner": "planner",
            "plan_approval": "plan_approval",
            "coder": "coder",
            "reviewer": "reviewer",
            "verifier": "verifier",
            "final_approval": "final_approval",
            "terminal": "terminal",
        },
    )

    # Every specialized worker reports back to the central Supervisor.
    for worker in (
        "planner",
        "plan_approval",
        "coder",
        "reviewer",
        "verifier",
        "final_approval",
    ):
        workflow.add_edge(worker, "orchestrator")

    workflow.add_edge("terminal", END)
    return workflow.compile(checkpointer=checkpointer)
