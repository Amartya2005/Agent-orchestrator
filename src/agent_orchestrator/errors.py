"""Domain exceptions used by the orchestrator."""


class OrchestratorError(Exception):
    """Base exception for expected orchestrator failures."""


class ConfigurationError(OrchestratorError):
    """Raised when runtime configuration is incomplete or invalid."""


class ModelProviderError(OrchestratorError):
    """Raised when a model provider cannot complete a request."""


class BudgetExceededError(OrchestratorError):
    """Raised before a model call would exceed a configured run budget."""


class UnsafePathError(OrchestratorError):
    """Raised when a workspace path violates the read-only access policy."""


class AgentOutputError(OrchestratorError):
    """Raised when an agent response cannot be validated."""
