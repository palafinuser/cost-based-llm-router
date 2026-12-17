class ProviderError(Exception):
    code = "PROVIDER_ERROR"
    public_message = "The provider could not complete the request."


class ProviderUnavailableError(ProviderError):
    code = "PROVIDER_UNAVAILABLE"
    public_message = "The configured provider is unavailable."


class ProviderTimeoutError(ProviderError):
    code = "PROVIDER_TIMEOUT"
    public_message = "The provider timed out."


class ProviderAuthenticationError(ProviderError):
    code = "PROVIDER_AUTHENTICATION_FAILED"
    public_message = "The provider could not be authenticated."


class ProviderRateLimitError(ProviderError):
    code = "PROVIDER_RATE_LIMITED"
    public_message = "The provider rate limit was reached."


class ProviderQuotaError(ProviderError):
    code = "PROVIDER_INSUFFICIENT_QUOTA"
    public_message = "The provider account has insufficient credits or quota."


class InvalidProviderResponseError(ProviderError):
    code = "INVALID_PROVIDER_RESPONSE"
    public_message = "The provider returned an invalid response."


class NoEligibleModelError(ProviderError):
    code = "NO_ELIGIBLE_MODEL"
    public_message = "No registered model satisfies the request requirements."


class BudgetExceededError(ProviderError):
    code = "BUDGET_EXCEEDED"
    public_message = "The configured spending budget has been exceeded."
    http_status = 429
