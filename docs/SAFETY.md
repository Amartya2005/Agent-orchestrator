# Safety and operating boundaries

## Default-deny workspace access

Workspace tools are read-only. They reject absolute paths, traversal, symlinks, environment files, private keys, credential files, database files, and paths outside the configured root. Directory enumeration excludes common generated directories and is bounded by configuration.

The repository snapshot is deliberately small. It is context for planning and generation, not a complete source archive.

## Proposed changes are not writes

The Coder returns ProposedFileChange records. Neither the Coder nor any other agent can write to the configured workspace. Final approval changes the run status to ready_for_human_application; it does not apply the changes.

A future patch-application feature must be a distinct, reviewable capability with path validation, previews, backups or worktrees, and explicit user approval.

## Human-in-the-loop

Two LangGraph interrupts are mandatory:

1. Plan approval before coding.
2. Final proposal approval after review and verification.

Approval is thread-scoped and persisted by the checkpointer. Do not share checkpoint databases between untrusted users.

## Model credentials

Credentials are read from environment variables named in model profiles. They are not stored in graph state, prompts, audit events, or logs. Do not put secrets in repository files or proposed changes.

## Model and budget controls

Model calls are capped per run. Input and output token use is estimated before a request and actual usage is recorded when returned by the provider. Monetary enforcement is applied when the selected profile has both input and output prices configured. If pricing is unknown, the run remains bounded by model-call and token limits, but cost is not known.

There are no automatic retries for provider errors. This avoids surprise duplicate spend.

## Verification risk

Static parsing and Ruff linting do not intentionally execute the proposed source files. Pytest does execute test and application code. It is disabled by default and must only be enabled for repositories whose code and dependencies are trusted.

Optional test execution is performed in a temporary copy with a reduced environment and a timeout. This is not an operating-system security sandbox and does not guarantee network or filesystem isolation. Use a disposable container or VM for untrusted repositories.

## Checkpoint data

Checkpoint databases can contain goals, plans, source excerpts, and proposed code. Keep .agent-orchestrator private and excluded from Git. Do not use a shared or publicly accessible checkpoint store.
