from app.contracts.responses import error_response


class ApiError(Exception):
    """Domain error mapped to a Night Watch HTTP status and {"error": code} body."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)

    def to_response(self) -> tuple[int, dict[str, str]]:
        """Return (status_code, error_body) for this ApiError."""
        return error_response(self.code)
