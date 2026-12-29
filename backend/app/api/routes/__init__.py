from . import chat, export, papers, recommend, search, settings, stats, subscriptions

all_routers = [
    search.router, papers.router, recommend.router, subscriptions.router,
    settings.router, export.router, stats.router, chat.router,
]

__all__ = ["all_routers"]
