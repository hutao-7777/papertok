"""API route aggregation."""

from . import search, papers, recommend, subscriptions, settings, export, stats, chat

__all__ = [
    "search",
    "papers",
    "recommend",
    "subscriptions",
    "settings",
    "export",
    "stats",
    "chat",
]
