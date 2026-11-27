"""Agent nodes and the central deterministic supervisor policy."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from langgraph.types import interrupt

from agent_orchestrator.agents.prompts import (
    CODER_SYSTEM,
    PLANNER_SYSTEM,
    REVIEWER_SYSTEM,
)
from agent_orchestrator.config import Settings
from agent_orchestrator.errors import AgentOutputError, OrchestratorError
from agent_orchestrator.models.base import ChatMessage
from agent_orchestrator.models.gateway import ModelGateway
from agent_orchestrator.schemas import (
    ApprovalDecision,
    ChangeBatch,
    Plan,
    ProposedFileChange,
    ReviewReport,
)
from agent_orchestrator.state import AgentState
from agent_orchestrator.tools.workspace import WorkspaceTools
from agent_orchestrator.verifier import VerificationRunner


@dataclass
class AgentServices:
    settings: Settings
    gateway: ModelGateway
    workspace: WorkspaceTools
    verifier: VerificationRunner


def _events(state: AgentState, name: str, details: str) -> list[dict[str, str]]:
    events = list(state.get("audit_events", []))
    events.append({"event": name, "details": details[:1000]})
    return events[-200:]


def _model_call(
    state: AgentState,
    services: AgentServices,
    role: str,
    system_prompt: str,
    user_prompt: str,
) -> tuple[str, dict[str, Any]]:
    calls_left = state.get("max_model_calls", services.settings.max_model_calls) - state.get(
        "model_calls", 0
    )
    tokens_left = state.get("max_total_tokens", services.settings.max_total_tokens) - state.get(
        "total_tokens", 0
    )
    known_cost = state.get("cost_estimate_known", True)
    remaining_cost = (
        max(
            0.0,
            state.get("budget_usd", services.settings.max_run_cost_usd)
            - state.get("cost_estimate_usd", 0.0),
        )
        if known_cost
        else None
    )
    response = services.gateway.complete(
        role,
        [
            ChatMessage(role="system", content=system_prompt),
            ChatMessage(role="user", content=user_prompt),
        ],
        remaining_calls=calls_left,
        remaining_tokens=tokens_left,
        remaining_cost_usd=remaining_cost,
    )
    cost = state.get("cost_estimate_usd", 0.0)
    cost_known = known_cost and response.cost_usd is not None
    if response.cost_usd is not None:
        cost += response.cost_usd
    usage = {
        "model_calls": state.get("model_calls", 0) + 1,
        "total_tokens": state.get("total_tokens", 0)
        + response.input_tokens
        + response.output_tokens,
        "cost_estimate_usd": cost,
        "cost_estimate_known": cost_known,
    }
    return response.content, usage


def _parse_object(content: str) -> dict[str, Any]:
    text = content.strip()
    fence = chr(96) * 3
    if text.startswith(fence):
        text = text.split("\n", 1)[-1]
        if text.endswith(fence):
            text = text[:-3].strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise AgentOutputError("The agent response did not contain a JSON object.")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AgentOutputError("The agent response contained invalid JSON.") from exc
    if not isinstance(value, dict):
        raise AgentOutputError("The agent response must be a JSON object.")
    return value


def _failure(state: AgentState, node: str, error: Exception) -> dict[str, Any]:
    message = f"{type(error).__name__}: {error}"[:2000]
    return {
        "status": "failed",
        "failure_message": message,
        "audit_events": _events(state, f"{node}_failed", message),
    }


def build_nodes(services: AgentServices) -> dict[str, Any]:
    """Create graph nodes with dependencies injected explicitly."""

    def orchestrator(state: AgentState) -> dict[str, Any]:
        status = state.get("status", "started")
        snapshot = state.get("workspace_snapshot")
        if status == "started":
            try:
                snapshot = services.workspace.snapshot()
                status = "planning"
            except OrchestratorError as exc:
                return _failure(state, "orchestrator", exc)

        next_action = "terminal"
        failure_message = state.get("failure_message", "")
        if status == "planning":
            next_action = "planner"
        elif status == "plan_ready":
            next_action = "plan_approval"
        elif status == "plan_approved":
            next_action = "coder"
        elif status == "coding_complete":
            next_action = "reviewer"
        elif status == "review_complete":
            review = state.get("review_report", {})
            if review.get("status") == "approved":
                next_action = "verifier"
            elif state.get("revision_count", 0) <= state.get("max_review_iterations", 0):
                next_action = "coder"
            else:
                status = "failed"
                failure_message = "Review revision limit reached without approval."
        elif status == "verification_passed":
            next_action = "final_approval"
        elif (
            status == "verification_failed"
            and state.get("revision_count", 0) <= state.get("max_review_iterations", 0)
        ):
            next_action = "coder"
        elif status == "verification_failed":
            status = "failed"
            failure_message = "Verification failed and the revision limit was reached."

        return {
            "workspace_snapshot": snapshot or "",
            "status": status,
            "next_action": next_action,
            "failure_message": failure_message,
            "audit_events": _events(
                state,
                "orchestrator_routed",
                f"Supervisor selected next action: {next_action}.",
            ),
        }

    def planner(state: AgentState) -> dict[str, Any]:
        try:
            user_prompt = (
                f"DEVELOPMENT GOAL:\n{state['goal']}\n\n"
                f"REPOSITORY SNAPSHOT:\n{state.get('workspace_snapshot', '')}\n\n"
                "Produce the plan in the required JSON schema."
            )
            content, usage = _model_call(
                state, services, "planner", PLANNER_SYSTEM, user_prompt
            )
            plan = Plan.model_validate(_parse_object(content))
            return {
                **usage,
                "plan": plan.model_dump(mode="json"),
                "status": "plan_ready",
                "audit_events": _events(
                    state, "planner_completed", f"Created {len(plan.tasks)} plan task(s)."
                ),
            }
        except (OrchestratorError, ValueError) as exc:
            return _failure(state, "planner", exc)

    def plan_approval(state: AgentState) -> dict[str, Any]:
        resume_value = interrupt(
            {
                "gate": "plan_approval",
                "run_id": state.get("run_id"),
                "goal": state.get("goal"),
                "plan": state.get("plan"),
                "message": "Approve this plan before the Coder is allowed to run.",
            }
        )
        try:
            decision = ApprovalDecision.model_validate(resume_value)
            status = "plan_approved" if decision.approved else "rejected"
            detail = decision.comment or (
                "Plan approved." if decision.approved else "Plan rejected."
            )
            return {
                "plan_approval": decision.model_dump(mode="json"),
                "status": status,
                "audit_events": _events(state, "plan_approval", detail),
            }
        except ValueError as exc:
            return _failure(state, "plan_approval", exc)

    def coder(state: AgentState) -> dict[str, Any]:
        try:
            user_prompt = (
                f"DEVELOPMENT GOAL:\n{state['goal']}\n\n"
                f"APPROVED PLAN:\n{json.dumps(state.get('plan', {}), ensure_ascii=False)}\n\n"
                f"REPOSITORY SNAPSHOT:\n{state.get('workspace_snapshot', '')}\n\n"
                "Implement the approved tasks as a proposal. Return complete file contents."
            )
            content, usage = _model_call(state, services, "coder", CODER_SYSTEM, user_prompt)
            batch = ChangeBatch.model_validate(_parse_object(content))
            for change in batch.changes:
                target = services.workspace.validate_relative_path(change.path)
                if change.operation == "create" and target.exists():
                    raise AgentOutputError(
                        f"Create proposal targets an existing path: {change.path}"
                    )
                if change.operation == "modify" and not target.is_file():
                    raise AgentOutputError(
                        f"Modify proposal must target an existing file: {change.path}"
                    )
            revision = state.get("revision_count", 0) + 1
            status = "coding_complete" if batch.changes else "no_changes"
            return {
                **usage,
                "revision_count": revision,
                "proposed_changes": [
                    change.model_dump(mode="json") for change in batch.changes
                ],
                "change_summary": batch.summary,
                "status": status,
                "audit_events": _events(
                    state,
                    "coder_completed",
                    f"{len(batch.changes)} proposed file change(s); revision {revision}.",
                ),
            }
        except (OrchestratorError, ValueError) as exc:
            return _failure(state, "coder", exc)

    def reviewer(state: AgentState) -> dict[str, Any]:
        try:
            # Fresh request by design: no Coder chat history or hidden reasoning is passed.
            review_context = {
                "original_goal": state.get("goal"),
                "approved_plan": state.get("plan"),
                "repository_snapshot": state.get("workspace_snapshot", ""),
                "proposed_changes": state.get("proposed_changes", []),
                "coder_summary": state.get("change_summary", ""),
            }
            content, usage = _model_call(
                state,
                services,
                "reviewer",
                REVIEWER_SYSTEM,
                json.dumps(review_context, ensure_ascii=False),
            )
            report = ReviewReport.model_validate(_parse_object(content))
            return {
                **usage,
                "review_report": report.model_dump(mode="json"),
                "status": "review_complete",
                "audit_events": _events(
                    state, "reviewer_completed", f"Review verdict: {report.status}."
                ),
            }
        except (OrchestratorError, ValueError) as exc:
            return _failure(state, "reviewer", exc)

    def verifier(state: AgentState) -> dict[str, Any]:
        try:
            changes = [
                ProposedFileChange.model_validate(item)
                for item in state.get("proposed_changes", [])
            ]
            report = services.verifier.verify(changes)
            return {
                "verification_report": report.model_dump(mode="json"),
                "status": (
                    "verification_passed"
                    if report.status == "passed"
                    else "verification_failed"
                ),
                "audit_events": _events(state, "verifier_completed", report.summary),
            }
        except (OrchestratorError, ValueError) as exc:
            return _failure(state, "verifier", exc)

    def final_approval(state: AgentState) -> dict[str, Any]:
        resume_value = interrupt(
            {
                "gate": "final_approval",
                "run_id": state.get("run_id"),
                "goal": state.get("goal"),
                "change_summary": state.get("change_summary"),
                "proposed_changes": state.get("proposed_changes", []),
                "review_report": state.get("review_report"),
                "verification_report": state.get("verification_report"),
                "message": (
                    "Approve this verified proposal as ready for human application. "
                    "No files will be written by this approval."
                ),
            }
        )
        try:
            decision = ApprovalDecision.model_validate(resume_value)
            status = "ready_for_human_application" if decision.approved else "rejected"
            detail = decision.comment or (
                "Proposal approved for human application."
                if decision.approved
                else "Proposal rejected."
            )
            return {
                "final_approval": decision.model_dump(mode="json"),
                "status": status,
                "audit_events": _events(state, "final_approval", detail),
            }
        except ValueError as exc:
            return _failure(state, "final_approval", exc)

    def terminal(state: AgentState) -> dict[str, Any]:
        status = state.get("status", "failed")
        detail = state.get("failure_message") or f"Run finished with status: {status}."
        return {"audit_events": _events(state, "run_finished", detail)}

    return {
        "orchestrator": orchestrator,
        "planner": planner,
        "plan_approval": plan_approval,
        "coder": coder,
        "reviewer": reviewer,
        "verifier": verifier,
        "final_approval": final_approval,
        "terminal": terminal,
    }


def route_from_orchestrator(state: AgentState) -> str:
    """Read the supervisor's validated next-action decision."""
    return state.get("next_action", "terminal")
