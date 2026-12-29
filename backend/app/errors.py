"""Application-level exceptions mapped to HTTP responses in main.py."""

from __future__ import annotations


class AppError(Exception):
    status_code: int = 500

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(AppError):
    status_code = 404


class InvalidInputError(AppError):
    status_code = 400


class ProviderError(AppError):
    status_code = 502
