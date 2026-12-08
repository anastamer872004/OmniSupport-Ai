"""Domain-specific exception hierarchy for graceful API error handling."""


class OmniSupportError(Exception):
    """Base exception for all OmniSupport AI domain errors."""

    def __init__(self, message: str, error_code: str = "internal_error") -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class ResourceNotFoundError(OmniSupportError):
    """Raised when a requested tenant, conversation, or order does not exist."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="resource_not_found")


class TenantIsolationError(OmniSupportError):
    """Raised when an operation attempts to cross tenant boundaries."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="tenant_isolation_violation")


class LLMProviderError(OmniSupportError):
    """Raised when an upstream LLM provider fails or times out."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="llm_provider_error")


class GuardrailViolationError(OmniSupportError):
    """Raised when inbound input fails safety or injection policies."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="guardrail_violation")


class ToolExecutionError(OmniSupportError):
    """Raised when a support tool fails input validation or execution."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="tool_execution_error")


class ConflictError(OmniSupportError):
    """Raised on resource or scheduling conflicts such as double bookings."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="conflict_error")


class ValidationError(OmniSupportError):
    """Raised when business-rule validation fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="validation_error")


class AuthenticationError(OmniSupportError):
    """Raised when credentials or JWT tokens are invalid or missing."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="authentication_error")


class AuthorizationError(OmniSupportError):
    """Raised when an authenticated user lacks role permissions."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, error_code="authorization_error")
