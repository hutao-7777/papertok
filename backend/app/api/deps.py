"""Typed accessors for app-level services."""

from __future__ import annotations

from fastapi import Request

from ..services.container import AppServices


def get_services(request: Request) -> AppServices:
    return request.app.state.services
