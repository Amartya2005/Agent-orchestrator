"""Proposal verification without modifying the user's workspace."""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Iterable

from agent_orchestrator.config import Settings
from agent_orchestrator.schemas import (
    ProposedFileChange,
    VerificationCheck,
    VerificationReport,
)
from agent_orchestrator.tools.workspace import IGNORED_DIRECTORIES, WorkspaceTools

SECRET_PATTERNS = (
    "-----BEGIN PRIVATE KEY-----",
    "-----BEGIN RSA PRIVATE KEY-----",
    "ghp_",
    "github_pat_",
    "sk-proj-",
    "AKIA",
)


class VerificationRunner:
    """Perform static checks and optionally run commands in a temporary overlay.

    Pytest is opt-in: test code is executable code. The temporary overlay and
    reduced environment are not a security sandbox.
    """

    def __init__(self, settings: Settings, workspace: WorkspaceTools) -> None:
        self.settings = settings
        self.workspace = workspace

    def verify(self, changes: Iterable[ProposedFileChange]) -> VerificationReport:
        change_list = list(changes)
        checks: list[VerificationCheck] = []
        seen: set[str] = set()

        for change in change_list:
            try:
                target = self.workspace.validate_relative_path(change.path)
                if change.path in seen:
                    raise ValueError("The proposal contains duplicate paths.")
                seen.add(change.path)
                if len(change.content.encode("utf-8")) > self.settings.max_file_bytes:
                    raise ValueError("The proposed file exceeds the configured size limit.")
                if change.operation == "create" and target.exists():
                    raise ValueError("A create operation targets an existing file.")
                if change.operation == "modify" and not target.is_file():
                    raise ValueError("A modify operation must target an existing regular file.")
                if any(pattern in change.content for pattern in SECRET_PATTERNS):
                    raise ValueError("The proposed content appears to contain a credential or key.")
                self._validate_content(change)
                checks.append(
                    VerificationCheck(
                        name=f"static:{change.path}",
                        status="passed",
                        details="Path, operation, size, secret markers, and file syntax are valid.",
                    )
                )
            except Exception as exc:
                checks.append(
                    VerificationCheck(
                        name=f"static:{change.path}",
                        status="failed",
                        details=str(exc)[:4000],
                    )
                )

        if not change_list:
            checks.append(
                VerificationCheck(
                    name="proposal",
                    status="skipped",
                    details="Coder produced no file changes; no source proposal was available to verify.",
                )
            )

        static_failed = any(check.status == "failed" for check in checks)
        if static_failed:
            checks.append(
                VerificationCheck(
                    name="command_execution",
                    status="skipped",
                    details="Command checks were skipped because at least one static proposal check failed.",
                )
            )
        else:
            if self.settings.verifier_run_ruff:
                checks.append(self._optional_command_check("ruff", change_list))
            else:
                checks.append(
                    VerificationCheck(
                        name="ruff",
                        status="skipped",
                        details="Ruff execution is disabled by configuration.",
                    )
                )

            if self.settings.verifier_run_pytest:
                checks.append(self._optional_command_check("pytest", change_list))
            else:
                checks.append(
                    VerificationCheck(
                        name="pytest",
                        status="skipped",
                        details="Pytest is disabled by default because it executes repository code.",
                    )
                )

        failed = any(check.status == "failed" for check in checks)
        summary = (
            f"Verification completed with {sum(c.status == 'failed' for c in checks)} "
            f"failed check(s), {sum(c.status == 'passed' for c in checks)} passed, and "
            f"{sum(c.status == 'skipped' for c in checks)} skipped."
        )
        return VerificationReport(
            status="failed" if failed else "passed",
            checks=checks,
            summary=summary,
        )

    @staticmethod
    def _validate_content(change: ProposedFileChange) -> None:
        suffix = Path(change.path).suffix.lower()
        if suffix == ".py":
            ast.parse(change.content, filename=change.path)
        elif suffix == ".json":
            json.loads(change.content)
        elif suffix == ".toml":
            tomllib.loads(change.content)

    def _optional_command_check(
        self,
        command_name: str,
        changes: list[ProposedFileChange],
    ) -> VerificationCheck:
        executable = shutil.which(command_name)
        if executable is None:
            return VerificationCheck(
                name=command_name,
                status="skipped",
                details=f"{command_name} is not installed in the current environment.",
            )

        try:
            with tempfile.TemporaryDirectory(prefix="agent-orchestrator-") as temporary:
                temporary_root = Path(temporary)
                overlay = temporary_root / "workspace"
                shutil.copytree(
                    self.workspace.root,
                    overlay,
                    ignore=self._copy_ignore,
                    symlinks=False,
                )
                self._apply_to_overlay(overlay, changes, self.settings.max_file_bytes)
                environment = self._reduced_environment(temporary_root)
                args = (
                    [executable, "check", "."]
                    if command_name == "ruff"
                    else [
                        sys.executable,
                        "-m",
                        "pytest",
                        "-q",
                        "-p",
                        "no:cacheprovider",
                    ]
                )
                result = subprocess.run(
                    args,
                    cwd=overlay,
                    env=environment,
                    capture_output=True,
                    text=True,
                    timeout=self.settings.verifier_timeout_seconds,
                    check=False,
                )
                output = (result.stdout + "\n" + result.stderr).strip()
                return VerificationCheck(
                    name=command_name,
                    status="passed" if result.returncode == 0 else "failed",
                    details=(
                        f"Exit code: {result.returncode}\n{output[-3500:]}"
                        if output
                        else f"Exit code: {result.returncode}"
                    ),
                )
        except subprocess.TimeoutExpired:
            return VerificationCheck(
                name=command_name,
                status="failed",
                details=f"{command_name} exceeded the configured timeout.",
            )
        except (OSError, ValueError) as exc:
            return VerificationCheck(
                name=command_name,
                status="failed",
                details=f"Could not run {command_name}: {type(exc).__name__}.",
            )

    @staticmethod
    def _copy_ignore(directory: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in names:
            path = Path(directory) / name
            lower = name.lower()
            suffix = Path(name).suffix.lower()
            if (
                path.is_symlink()
                or name in IGNORED_DIRECTORIES
                or name.startswith(".env")
                or name in {".npmrc", ".pypirc", "credentials", "credentials.json"}
                or "secret" in lower
                or "credential" in lower
                or suffix in {".pem", ".key", ".p12", ".pfx", ".sqlite", ".db"}
            ):
                ignored.add(name)
        return ignored

    @staticmethod
    def _apply_to_overlay(
        overlay: Path,
        changes: list[ProposedFileChange],
        max_file_bytes: int,
    ) -> None:
        safe_root = overlay.resolve()
        for change in changes:
            normalized = change.path.replace("\\", "/")
            relative = Path(normalized)
            if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
                raise ValueError("Unsafe proposed path cannot be applied to verification overlay.")
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                raise ValueError("Generated or internal paths cannot be applied to verification overlay.")
            if len(change.content.encode("utf-8")) > max_file_bytes:
                raise ValueError("Proposed file exceeds the verification overlay size limit.")
            destination = safe_root.joinpath(*relative.parts)
            if not destination.resolve(strict=False).is_relative_to(safe_root):
                raise ValueError("Proposed path escaped the verification overlay.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists() and destination.is_symlink():
                raise ValueError("Verification overlay refuses to overwrite symlinks.")
            destination.write_text(change.content, encoding="utf-8")

    @staticmethod
    def _reduced_environment(temporary_root: Path) -> dict[str, str]:
        allowed = ("PATH", "SYSTEMROOT", "WINDIR", "PATHEXT")
        environment = {key: os.environ[key] for key in allowed if key in os.environ}
        environment.update(
            {
                "HOME": str(temporary_root),
                "USERPROFILE": str(temporary_root),
                "TEMP": str(temporary_root),
                "TMP": str(temporary_root),
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PIP_NO_INDEX": "1",
                "CI": "1",
            }
        )
        return environment
