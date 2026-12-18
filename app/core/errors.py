class GatewayError(Exception):
    def __init__(self, type: str, message: str, status: int, headers:dict[str,str]| None=None):
        super().__init__(message)
        self.type, self.message, self.status, self.headers = type, message, status, headers


from typing import Optional

def from_status(status: Optional[int], provider: str) -> GatewayError:
    """Map a provider's HTTP status to ours."""
    if status == 429:
        return GatewayError("rate_limited", f"{provider} rate limit reached", 429)
    if status in (408, 504):
        return GatewayError("provider_timeout", f"{provider} timed out", 504)
    if status in (400, 404, 413, 422):
        return GatewayError("invalid_request", f"{provider} rejected the request", 400)
    # Includes 401/403: a bad provider key is our fault, not the client's
    return GatewayError("provider_error", f"{provider} request failed", 502)