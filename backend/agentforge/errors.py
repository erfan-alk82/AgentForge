"""Structured application errors mapped to safe API responses."""

from __future__ import annotations


class AppError(Exception):
    """An error that is safe to show to the API client."""

    status_code = 400

    def __init__(self, code: str, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409
