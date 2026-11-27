# Architecture

## Design goals

1. Explicit control over opaque autonomy.
2. A central supervisor owns routing and termination decisions.
3. Generation and verification are separate responsibilities.
4. Reviewer requests use fresh model context.
5. State is typed, bounded, checkpointable, and inspectable.
6. Human approval is mandatory after planning and before a proposal is marked ready.
7. Repository access starts read-only. Proposed changes are not applied automatically.

## Runtime flow

~~~mermaid
flowchart TD
    A[START] --> B[Orchestrator]
    B --> C[Planner]
    C --> D{Human plan approval}
    D -->|Approve| E[Coder]
    D -->|Reject| T[Terminal]
    E --> F[Fresh-context Reviewer]
    F -->|Approved| G[Verifier]
    F -->|Changes requested, budget remains| E
    F -->|Limit reached or error| T
    G -->|Checks pass| H{Human final approval}
    G -->|Checks fail, revision remains| E
    G -->|Limit reached or error| T
    H -->|Approve proposal| T
    H -->|Reject proposal| T
    T --> I[END]
~~~

## State and persistence

AgentState is a TypedDict used as the LangGraph state schema. Structured payloads crossing agent boundaries are validated using Pydantic models. State values are JSON-compatible dictionaries, lists, numbers, and strings so they can be checkpointed and inspected.

Each run has a thread_id. The CLI uses LangGraph's SQLite checkpointer. Checkpoints allow a process to stop at a human approval interrupt and resume later using the same thread ID. The local SQLite file is runtime data and is excluded from Git.

The checkpointer is intended for local development and lightweight single-process operation. It is not a multi-user or horizontally scaled persistence layer.

## Agent responsibilities

### Orchestrator
Initializes the run, collects a bounded repository snapshot, and routes graph execution. Routing is implemented as deterministic conditional edges, not open-ended model instructions.

### Planner
Converts the goal and repository snapshot into a bounded plan. Each task has an identifier, description, acceptance criteria, and dependencies. The plan cannot proceed without human approval.

### Coder
Receives the approved plan and a bounded repository snapshot. It returns proposed file changes as structured data. It has no filesystem write tool.

### Reviewer
Performs an independent review request with the original goal, approved plan, repository snapshot, and proposed changes. It is not passed the Coder's chat history or hidden reasoning. Its output is a structured verdict and findings.

### Verifier
Checks paths, sensitive-file rules, file size limits, Python syntax, JSON syntax, and TOML syntax. Ruff can optionally run on a temporary overlay. Pytest is opt-in because it executes repository code. Verification does not apply changes to the user's working tree.

## Model gateway

ModelGateway maps each role to a ModelProfile. The default profile is deterministic mock mode. API mode supports OpenAI-compatible Chat Completions endpoints and the Anthropic Messages API through standard-library HTTP clients.

Provider-specific SDKs are not required; the adapters use the Python standard library. Provider access requires API credentials and API billing. Consumer chat subscriptions are not runtime API credentials.

Pricing is never inferred from model names. Monetary estimates are available only when input and output token prices are explicitly configured. Independent model-call and token limits remain enforced regardless of pricing configuration.

## Extension points

- Implement ChatModel for an additional provider.
- Add role profiles without changing agent node contracts.
- Inject a different LangGraph checkpointer into build_graph.
- Add more static verifier checks without granting filesystem write access.
- Add a separately reviewed patch-application layer in a future phase.

## Deliberate non-goals

This version does not provide multi-repository orchestration, production multi-user SaaS, autonomous deployment, long-term cross-project memory, peer-to-peer swarm chat, automatic patch application, commits, merges, or branch manipulation.
