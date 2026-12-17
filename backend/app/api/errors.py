"""Errors that map to safe, user-facing HTTP responses."""


class ApiError(Exception):
    """An expected failure. `message` is safe to show to the user."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def bad_request(message: str, code: str = "BAD_REQUEST") -> ApiError:
    return ApiError(400, code, message)


def not_found(message: str = "We could not find that.") -> ApiError:
    return ApiError(404, "NOT_FOUND", message)


def conflict(message: str, code: str = "CONFLICT") -> ApiError:
    return ApiError(409, code, message)
