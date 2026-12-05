"""Domain exceptions for fail-closed compliance and execution safety."""


class APMSError(Exception):
    """Base exception for all APMS domain errors."""

    status_code: int = 400
    error_code: str = "APMS_ERROR"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(APMSError):
    status_code = 404
    error_code = "NOT_FOUND"


class ValidationError(APMSError):
    status_code = 422
    error_code = "VALIDATION_ERROR"


class StaleMarketDataError(APMSError):
    status_code = 503
    error_code = "STALE_MARKET_DATA"


class ComplianceRejectedError(APMSError):
    status_code = 403
    error_code = "COMPLIANCE_REJECTED"


class UnauthorizedExecutionError(APMSError):
    status_code = 403
    error_code = "UNAUTHORIZED_EXECUTION"


class DuplicateExecutionError(APMSError):
    status_code = 409
    error_code = "DUPLICATE_EXECUTION"


class ExpiredApprovalError(UnauthorizedExecutionError):
    error_code = "EXPIRED_APPROVAL"


class PolicyDriftError(UnauthorizedExecutionError):
    error_code = "POLICY_DRIFT"


class TamperedOrderError(UnauthorizedExecutionError):
    error_code = "TAMPERED_ORDER"


class InsufficientFundsError(APMSError):
    status_code = 409
    error_code = "INSUFFICIENT_FUNDS"


class ComplianceUnavailableError(APMSError):
    status_code = 503
    error_code = "COMPLIANCE_UNAVAILABLE"
