"""Validated data contracts shared between agents and graph nodes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


AgentRole = Literal["orchestrator", "planner", "coder", "reviewer", "verifier"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanTask(StrictModel):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=4000)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=12)
    dependencies: list[str] = Field(default_factory=list, max_length=12)


class Plan(StrictModel):
    summary: str = Field(min_length=5, max_length=2000)
    tasks: list[PlanTask] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def validate_task_graph(self) -> Plan:
        task_ids = [task.id for task in self.tasks]
        if len(task_ids) != len(set(task_ids)):
            raise ValueError("Plan task IDs must be unique.")
        known = set(task_ids)
        graph = {task.id: set(task.dependencies) for task in self.tasks}
        for task in self.tasks:
            unknown = graph[task.id] - known
            if unknown:
                raise ValueError(
                    f"Task {task.id!r} has unknown dependencies: {sorted(unknown)}"
                )
            if task.id in graph[task.id]:
                raise ValueError(f"Task {task.id!r} cannot depend on itself.")

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visiting:
                raise ValueError("Plan task dependencies must not contain a cycle.")
            if task_id in visited:
                return
            visiting.add(task_id)
            for dependency in graph[task_id]:
                visit(dependency)
            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in graph:
            visit(task_id)
        return self


class ProposedFileChange(StrictModel):
    path: str = Field(min_length=1, max_length=240)
    operation: Literal["create", "modify"]
    content: str = Field(max_length=200000)
    rationale: str = Field(min_length=5, max_length=1200)


class ChangeBatch(StrictModel):
    summary: str = Field(min_length=5, max_length=2000)
    changes: list[ProposedFileChange] = Field(default_factory=list, max_length=30)


class ReviewFinding(StrictModel):
    severity: Literal["critical", "high", "medium", "low", "info"]
    message: str = Field(min_length=3, max_length=2000)
    path: str | None = Field(default=None, max_length=240)
    recommendation: str | None = Field(default=None, max_length=2000)


class ReviewReport(StrictModel):
    status: Literal["approved", "changes_requested"]
    summary: str = Field(min_length=5, max_length=2000)
    findings: list[ReviewFinding] = Field(default_factory=list, max_length=50)


class VerificationCheck(StrictModel):
    name: str
    status: Literal["passed", "failed", "skipped"]
    details: str = Field(max_length=4000)


class VerificationReport(StrictModel):
    status: Literal["passed", "failed"]
    checks: list[VerificationCheck] = Field(default_factory=list)
    summary: str = Field(min_length=5, max_length=2000)


class ApprovalDecision(StrictModel):
    approved: bool
    comment: str = Field(default="", max_length=2000)


class UsageRecord(StrictModel):
    role: AgentRole
    model: str
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)
