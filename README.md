# Agent Dev Orchestrator

A controlled, cost-aware multi-agent software development orchestrator built with Python, LangGraph, and Pydantic.

The system separates planning, code generation, independent review, and verification. It uses a central supervisor, typed shared state, checkpointed human approval gates, bounded iteration, and a proposal-first workspace model.

> **Project status:** initial implementation in progress. The repository is not an autonomous coding service. It produces inspectable change proposals; it does not silently write to a project, commit, merge, or deploy.

## Architecture

`Orchestrator → Planner → Human plan approval → Coder → Fresh-context Reviewer → Verifier → Human final approval`

The Orchestrator controls conditional routing. Review or verification failures may return work to the Coder, subject to a strict iteration limit. The Reviewer receives the goal, accepted plan, repository snapshot, and proposed changes in a new model request; it does not receive the Coder's conversation history.

## Agents

| Agent | Responsibility |
|---|---|
| Orchestrator | Initializes the run and controls routing and limits |
| Planner | Produces a structured plan, task dependencies, and acceptance criteria |
| Coder | Produces proposed file changes for assigned tasks |
| Reviewer | Independently evaluates proposals against the goal and plan |
| Verifier | Checks change safety and syntax; optional lint/test execution is explicitly configured |

## Safety defaults

- Model mode defaults to deterministic mock mode.
- No model API key is required for tests or the mock workflow.
- Workspace tools are read-only and reject traversal and sensitive paths.
- Generated changes are proposals, not automatically applied.
- Planning and final approval use LangGraph interrupts and require a thread ID.
- Review iterations, model calls, token estimates, output sizes, and run cost are bounded.
- Test execution is opt-in because test code can execute arbitrary code.
- No automatic Git write, commit, merge, deployment, or network discovery.

## Quick start

Requires Python 3.11 or newer.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
ruff check .
```

Run the deterministic mock workflow:

```bash
agent-orchestrator run --goal "Add a health-check endpoint" --workspace .
```

The first invocation pauses at the plan approval gate. Copy the displayed thread ID and approve or reject the plan:

```bash
agent-orchestrator resume --thread-id <THREAD_ID> --decision approve
```

After coding, review, and verification, the workflow pauses again for final approval. Approving it marks the proposal as ready for a human to inspect and apply; it does not write files.

Inspect a persisted run:

```bash
agent-orchestrator status --thread-id <THREAD_ID>
```

The default SQLite checkpoint database is stored at `.agent-orchestrator/checkpoints.sqlite`.

## Model providers

Mock mode is the default and is suitable for tests and workflow development. API mode supports OpenAI-compatible Chat Completions endpoints and the Anthropic Messages API through standard-library HTTP clients.

Configure role-specific providers with environment variables such as:

```dotenv
ORCH_PLANNER_PROVIDER=anthropic
ORCH_PLANNER_MODEL=<model-name>
ANTHROPIC_API_KEY=<your-api-key>

ORCH_CODER_PROVIDER=openai
ORCH_CODER_MODEL=<model-name>
OPENAI_API_KEY=<your-api-key>
```

Never commit real credentials. Use environment variables or a secret manager. Consumer subscriptions such as ChatGPT Go or Claude Pro do not automatically provide API credentials or API usage; runtime API calls require separately provisioned provider API access and billing.

Provider pricing is not guessed. Set role-specific input/output price-per-million-token variables to enable monetary cost estimates. Call and token limits still apply when pricing is not configured.

## Configuration

See `.env.example` for the supported settings and defaults. Important controls include:

- `ORCH_MAX_REVIEW_ITERATIONS`
- `ORCH_MAX_MODEL_CALLS`
- `ORCH_MAX_TOTAL_TOKENS`
- `ORCH_MAX_RUN_COST_USD`
- `ORCH_VERIFIER_RUN_RUFF`
- `ORCH_VERIFIER_RUN_PYTEST`

Pytest execution is disabled by default. Enable it only for repositories whose tests you trust.

## Project layout

```text
src/agent_orchestrator/
  agents/       Planner, Coder, Reviewer, and orchestration nodes
  models/       Model protocol, provider adapters, and gateway
  tools/        Read-only workspace and Git inspection
  cli.py        Command-line interface
  config.py     Typed settings and environment loading
  graph.py      LangGraph workflow and approval routing
  persistence.py SQLite checkpoint lifecycle
  schemas.py    Validated plans, changes, reviews, and reports
  state.py      Typed LangGraph shared state
  verifier.py   Static and optional command verification
tests/
docs/
```

## Development status

The intended scope is a single-repository, human-supervised development workflow. Multi-repository orchestration, autonomous deployment, production multi-user SaaS, cross-project long-term memory, and free-form agent swarms are out of scope.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SAFETY.md](docs/SAFETY.md), and [docs/ROADMAP.md](docs/ROADMAP.md).

## License

MIT
