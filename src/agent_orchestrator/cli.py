"""Command-line interface for starting, resuming, and inspecting runs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from langgraph.types import Command

from agent_orchestrator.config import Settings
from agent_orchestrator.errors import OrchestratorError
from agent_orchestrator.graph import build_graph
from agent_orchestrator.models.gateway import ModelGateway
from agent_orchestrator.persistence import open_checkpointer
from agent_orchestrator.state import new_run_state


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-orchestrator",
        description="Run a controlled, human-supervised software development workflow.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Start a new development run.")
    run_parser.add_argument("--goal", required=True, help="The development goal.")
    run_parser.add_argument("--workspace", type=Path, default=None)
    run_parser.add_argument("--thread-id", default=None, help="Optional stable run thread ID.")

    resume_parser = subparsers.add_parser("resume", help="Approve or reject the current gate.")
    resume_parser.add_argument("--thread-id", required=True)
    resume_parser.add_argument("--decision", choices=("approve", "reject"), required=True)
    resume_parser.add_argument("--comment", default="")
    resume_parser.add_argument("--workspace", type=Path, default=None)

    status_parser = subparsers.add_parser("status", help="Inspect a checkpointed run.")
    status_parser.add_argument("--thread-id", required=True)
    status_parser.add_argument("--workspace", type=Path, default=None)
    return parser


def _settings(workspace_override: Path | None) -> Settings:
    settings = Settings.from_env(workspace_override=workspace_override)
    root = settings.workspace_root.expanduser().resolve()
    database = settings.checkpoint_db
    if not database.is_absolute():
        database = root / database
    return settings.model_copy(update={"workspace_root": root, "checkpoint_db": database})


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "value"):
        return _json_safe(value.value)
    if hasattr(value, "model_dump"):
        return _json_safe(value.model_dump(mode="json"))
    return value


def _print_result(result: dict[str, Any], thread_id: str) -> None:
    interrupts = result.get("__interrupt__", [])
    if interrupts:
        pending = [getattr(item, "value", item) for item in interrupts]
        payload = {
            "thread_id": thread_id,
            "status": result.get("status"),
            "pending_approval": _json_safe(pending),
            "next_command": (
                "agent-orchestrator resume --thread-id "
                f"{thread_id} --decision approve"
            ),
        }
    else:
        payload = {
            "thread_id": thread_id,
            "status": result.get("status"),
            "failure_message": result.get("failure_message"),
            "plan": result.get("plan"),
            "change_summary": result.get("change_summary"),
            "proposed_changes": result.get("proposed_changes", []),
            "review_report": result.get("review_report"),
            "verification_report": result.get("verification_report"),
            "model_calls": result.get("model_calls", 0),
            "total_tokens": result.get("total_tokens", 0),
            "cost_estimate_usd": (
                result.get("cost_estimate_usd")
                if result.get("cost_estimate_known", False)
                else None
            ),
            "cost_estimate_known": result.get("cost_estimate_known", False),
        }
    print(json.dumps(_json_safe(payload), indent=2, ensure_ascii=False, default=str))


def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    try:
        settings = _settings(args.workspace)
        gateway = ModelGateway(settings)
        with open_checkpointer(settings.checkpoint_db) as checkpointer:
            graph = build_graph(settings, checkpointer, gateway)
            if args.command == "run":
                state = new_run_state(args.goal, settings)
                thread_id = args.thread_id or state["run_id"]
                config = {"configurable": {"thread_id": thread_id}}
                result = graph.invoke(state, config=config)
                _print_result(result, thread_id)
                return

            config = {"configurable": {"thread_id": args.thread_id}}
            if args.command == "resume":
                result = graph.invoke(
                    Command(
                        resume={
                            "approved": args.decision == "approve",
                            "comment": args.comment,
                        }
                    ),
                    config=config,
                )
                _print_result(result, args.thread_id)
                return

            snapshot = graph.get_state(config)
            if not snapshot.values:
                print(
                    f"No checkpointed run found for thread {args.thread_id}.",
                    file=sys.stderr,
                )
                raise SystemExit(2)
            print(
                json.dumps(
                    {
                        "thread_id": args.thread_id,
                        "status": snapshot.values.get("status"),
                        "next_nodes": list(snapshot.next),
                        "state": _json_safe(dict(snapshot.values)),
                    },
                    indent=2,
                    ensure_ascii=False,
                    default=str,
                )
            )
    except OrchestratorError as exc:
        print(f"Orchestrator error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        print(
            "Interrupted. Any completed checkpoint can be resumed with its thread ID.",
            file=sys.stderr,
        )
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
