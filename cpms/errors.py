"""Exceptions raised by the domain and shown to the user by the view layer."""


class CpmsError(Exception):
    """Base class: every expected, user-presentable failure derives from it."""


class ValidationError(CpmsError):
    """The submitted data is malformed."""


class BusinessRuleError(CpmsError):
    """The request is well formed but a business rule (BR1-BR12) forbids it."""


class InvalidTransitionError(BusinessRuleError):
    """A state change that the state diagrams (Section 14) do not allow."""


class ConfirmationRequiredError(CpmsError):
    """The action is allowed, but only after the user explicitly confirms it."""


class NotFoundError(CpmsError):
    """The requested entity does not exist (or is not visible to the user)."""


class AuthorizationError(CpmsError):
    """The user's role does not allow this action."""


class ExternalServiceError(CpmsError):
    """SIS/HR, the payment gateway or the notification service is unavailable."""


class PaymentDeclinedError(ExternalServiceError):
    """The payment gateway refused the charge."""
