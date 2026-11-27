# Contributing

## Development setup

Use Python 3.11 or newer.

1. Create and activate a virtual environment.
2. Install the project with development dependencies: python -m pip install -e ".[dev]".
3. Run the test suite with: python -m pytest.
4. Run Ruff with: python -m ruff check ..

## Engineering rules

- Preserve the supervisor plus generator-critic architecture.
- Keep the shared state typed and checkpoint-friendly.
- Validate all model output at agent boundaries.
- Keep the Reviewer independent from the Coder conversation history.
- Never give agents workspace write access as a shortcut.
- Keep provider credentials outside source control and graph state.
- Add tests for new conditional routes, approval gates, and failure paths.
- Do not enable test execution for untrusted repositories without a proper sandbox.

## Pull requests

Explain the design decision, safety impact, tests executed, and any limitations. Do not claim checks passed unless they were run.
