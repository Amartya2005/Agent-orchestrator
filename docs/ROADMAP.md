# Development roadmap

This implementation combines the first planned milestones into a usable, bounded single-repository MVP. Further expansion should remain incremental.

| Phase | Scope | Status |
|---|---|---|
| 0 | Repository reconnaissance and boundaries | Complete for empty repository |
| 1 | Python package, configuration, typed contracts, tests | Implemented in initial foundation |
| 2 | Provider-neutral model gateway, mock/OpenAI-compatible/Anthropic adapters, quotas | Implemented |
| 3 | LangGraph StateGraph, conditional routing, SQLite checkpoints | Implemented |
| 4 | Structured Planner and plan approval interrupt | Implemented |
| 5 | Coder, bounded workspace snapshot, proposal-only changes | Implemented |
| 6 | Independent fresh-context Reviewer and feedback loop | Implemented |
| 7 | Static Verifier and optional Ruff/Pytest execution | Implemented |
| 8 | Supervisor routing, model-call/token/cost limits, bounded revisions | Implemented |
| 9 | Human final approval; no automatic Git/file mutation | Implemented as approval boundary |
| 10 | End-to-end tests, CI, documentation | Included; local/provider validation remains environment-dependent |

## Explicitly deferred

- Applying patches to a working tree.
- Git branch/worktree/commit/push automation.
- Multi-repository and large-monorepo indexing.
- Multi-user service/API and authentication.
- Distributed execution and production database checkpointing.
- Provider-native integrations beyond the two included adapters.
- Long-term project memory across independent runs.
- Autonomous deployment.

## Recommended next hardening work

1. Run the workflow against a disposable sample repository with real provider API credentials.
2. Add provider contract tests using recorded, non-secret fixtures.
3. Design a sandboxed execution environment before enabling untrusted test execution.
4. Add an explicit patch preview and approval/apply subsystem before any filesystem write capability.
5. Evaluate checkpoint encryption/retention and production persistence only if the deployment model requires them.
