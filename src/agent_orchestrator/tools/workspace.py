"""Read-only, path-restricted repository inspection tools."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path, PurePosixPath, PureWindowsPath

from agent_orchestrator.errors import UnsafePathError

IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "env",
    "ENV",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "node_modules",
    "dist",
    "build",
    ".agent-orchestrator",
    ".dist",
}
SENSITIVE_NAMES = {
    ".npmrc",
    ".pypirc",
    "id_rsa",
    "id_ed25519",
    "credentials",
    "credentials.json",
    "secrets.json",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".sqlite", ".sqlite3", ".db"}
SECRET_PATTERNS = (
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        re.DOTALL,
    ),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{15,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
)
ASSIGNMENT_SECRET_PATTERN = re.compile(
    r"""(?i)\b(api[_-]?key|client[_-]?secret|access[_-]?token|password)\b"""
    r"""(\s*[:=]\s*)(['"])[^'"]{8,}\3"""
)


class WorkspaceTools:
    """A bounded, read-only view of one local repository directory."""

    def __init__(
        self,
        root: Path,
        *,
        max_files: int = 2000,
        max_file_bytes: int = 1_000_000,
        max_context_chars: int = 30000,
    ) -> None:
        self.root = root.expanduser().resolve()
        self.max_files = max_files
        self.max_file_bytes = max_file_bytes
        self.max_context_chars = max_context_chars
        if not self.root.exists() or not self.root.is_dir():
            raise UnsafePathError("The configured workspace must be an existing directory.")

    @staticmethod
    def is_sensitive_name(name: str) -> bool:
        lowered = name.lower()
        return (
            lowered.startswith(".env")
            or lowered in SENSITIVE_NAMES
            or Path(lowered).suffix in SENSITIVE_SUFFIXES
            or "secret" in lowered
            or "credential" in lowered
        )

    @staticmethod
    def redact_sensitive_text(content: str) -> str:
        """Redact common credential formats before source enters a model prompt."""
        redacted = content
        for pattern in SECRET_PATTERNS:
            redacted = pattern.sub("[REDACTED_SECRET]", redacted)
        return ASSIGNMENT_SECRET_PATTERN.sub(
            lambda match: f"{match.group(1)}{match.group(2)}[REDACTED_SECRET]",
            redacted,
        )

    def validate_relative_path(self, raw_path: str) -> Path:
        normalized = raw_path.replace("\\", "/")
        posix = PurePosixPath(normalized)
        windows = PureWindowsPath(raw_path)
        if (
            not normalized
            or posix.is_absolute()
            or windows.is_absolute()
            or windows.drive
            or any(part in {"", ".", ".."} for part in posix.parts)
        ):
            raise UnsafePathError(f"Unsafe repository-relative path: {raw_path!r}")
        if any(
            self.is_sensitive_name(part) or part in IGNORED_DIRECTORIES
            for part in posix.parts
        ):
            raise UnsafePathError("Sensitive or generated paths are not available to agents.")
        candidate = self.root.joinpath(*posix.parts)
        current = self.root
        for part in posix.parts:
            current = current / part
            if current.is_symlink():
                raise UnsafePathError("Symlinks are not followed by workspace tools.")
        resolved = candidate.resolve(strict=False)
        if not resolved.is_relative_to(self.root):
            raise UnsafePathError("The requested path is outside the configured workspace.")
        return resolved

    def list_files(self) -> list[str]:
        results: list[str] = []
        for current, directories, filenames in os.walk(self.root, followlinks=False):
            current_path = Path(current)
            directories[:] = [
                name
                for name in directories
                if name not in IGNORED_DIRECTORIES
                and not self.is_sensitive_name(name)
                and not name.startswith(".venv")
                and not (current_path / name).is_symlink()
            ]
            for filename in filenames:
                if self.is_sensitive_name(filename):
                    continue
                path = current_path / filename
                if path.is_symlink() or not path.is_file():
                    continue
                relative = path.relative_to(self.root).as_posix()
                results.append(relative)
                if len(results) >= self.max_files:
                    return sorted(results)
        return sorted(results)

    def read_text(self, raw_path: str) -> str:
        path = self.validate_relative_path(raw_path)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(raw_path)
        if path.stat().st_size > self.max_file_bytes:
            raise UnsafePathError("The requested file exceeds the configured size limit.")
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise UnsafePathError("Binary or non-UTF-8 files are not exposed to agents.") from exc
        return self.redact_sensitive_text(content)

    def snapshot(self) -> str:
        """Return a small, deterministic snapshot without exposing secret values."""
        files = self.list_files()
        lines = ["REPOSITORY FILES (bounded listing):"]
        lines.extend(f"- {path}" for path in files)
        selected: list[str] = []
        for path in files:
            lower = path.lower()
            if (
                path in {"README.md", "pyproject.toml", "package.json"}
                or lower.startswith("docs/")
                or (lower.startswith("src/") and lower.endswith(".py"))
            ):
                selected.append(path)
            if len(selected) >= 24:
                break

        remaining = self.max_context_chars - sum(len(line) + 1 for line in lines)
        for relative in selected:
            if remaining <= 0:
                break
            try:
                content = self.read_text(relative)
            except (FileNotFoundError, UnsafePathError):
                continue
            excerpt = content[: min(6000, remaining)]
            section = f"\n--- FILE: {relative} ---\n{excerpt}"
            lines.append(section)
            remaining -= len(section)
        return "\n".join(lines)[: self.max_context_chars]

    def git_status(self) -> str:
        """Return Git status without modifying the repository."""
        try:
            result = subprocess.run(
                ["git", "-C", str(self.root), "status", "--short", "--branch"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "Git status unavailable."
        if result.returncode != 0:
            return "This workspace is not a readable Git working tree."
        return result.stdout.strip() or "Git working tree is clean."
