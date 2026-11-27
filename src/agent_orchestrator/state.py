"""Typed shared state and initial run-state construction."""

from __future__ import annotations

from typing import Any, TypedDict
from uuid import uuid4

from agent_orchestrator.config import Settings


class AgentState(TypedDict, total=False):
    run_id: str
    goal: str
    workspace_root: str
    workspace_snapshot: str
    status: str
    next_action: str
    plan: dict[str, Any]
    plan_approval: dict[str, Any]
    proposed_changes: list[dict[str, Any]]
    change_summary: str
    review_report: dict[str, Any]
    verification_report: dict[str, Any]
    final_approval: dict[str, Any]
    revision_count: int
    max_review_iterations: int
    budget_usd: float
    cost_estimate_usd: float
    cost_estimate_known: bool
    model_calls: int
    max_model_calls: int
    total_tokens: int
    max_total_tokens: int
    failure_message: str
    audit_events: list[dict[str, Any]]


def new_run_state(goal: str, settings: Settings) -> AgentState:
    """Create a validated, bounded starting state for one orchestration run."""
    normalized_goal = goal.strip()
    if not normalized_goal:
        raise ValueError("The development goal must not be empty.")
    if len(normalized_goal) > 12000:
        raise ValueError("The development goal exceeds the 12,000-character limit.")

    return AgentState(
        run_id=str(uuid4()),
        goal=normalized_goal,
        workspace_root=str(settings.workspace_root.resolve()),
        status="started",
        next_action="orchestrator",
        revision_count=0,
        max_review_iterations=settings.max_review_iterations,
        budget_usd=settings.max_run_cost_usd,
        cost_estimate_usd=0.0,
        cost_estimate_known=True,
        model_calls=0,
        max_model_calls=settings.max_model_calls,
        total_tokens=0,
        max_total_tokens=settings.max_total_tokens,
        audit_events=[],
    )
