"""AppServices container: assembles every service and supports reconfiguration."""

from __future__ import annotations

from ..config import AgentConfig
from ..infra.db.database import Database, migrate_legacy_db
from ..infra.db.repositories import (
    PapersRepo, PreferencesRepo, ProfileRepo, RecLogRepo,
    SearchRepo, SettingsRepo, StatsRepo, SubscriptionsRepo,
)
from ..infra.llm import create_llm_client
from ..infra.llm.base import LLMClient
from ..infra.sources.arxiv import ArxivProvider
from ..infra.sources.base import PaperProvider
from .chat_service import ChatService
from .export_service import ExportService
from .profile_service import ProfileService
from .recommend_service import RecommendService
from .scheduler import SubscriptionScheduler
from .scoring_service import ScoringService
from .search_service import SearchService
from .settings_service import SettingsService
from .subscription_service import SubscriptionService


class AppServices:
    def __init__(
        self,
        config: AgentConfig,
        db: Database,
        llm: LLMClient,
        provider: PaperProvider,
    ):
        self.config = config
        self.db = db
        self.llm = llm
        self.provider = provider

        self.papers = PapersRepo(db)
        self.search_repo = SearchRepo(db)
        self.preferences = PreferencesRepo(db)
        self.profile_repo = ProfileRepo(db)
        self.settings_repo = SettingsRepo(db)
        self.subscriptions_repo = SubscriptionsRepo(db)
        self.reclog = RecLogRepo(db)
        self.stats_repo = StatsRepo(db)

        self.scoring = ScoringService(llm, config, self.papers)
        self.search = SearchService(
            config, llm, provider, self.papers, self.search_repo, self.scoring
        )
        self.profile = ProfileService(self.preferences, self.profile_repo, self.papers)
        self.recommend = RecommendService(
            config, self.papers, self.profile_repo, self.preferences,
            self.subscriptions_repo, self.reclog, provider,
        )
        self.subscriptions = SubscriptionService(self.subscriptions_repo)
        self.scheduler = SubscriptionScheduler(self.subscriptions_repo, self.papers, provider)
        self.chat = ChatService(llm, config, self.search, self.scoring, self.papers)
        self.export = ExportService(self.papers)
        self.settings = SettingsService(config, self.settings_repo, self.reconfigure)

    @classmethod
    async def create(cls, config: AgentConfig) -> "AppServices":
        migrate_legacy_db(config.db_path)
        db = Database(config.db_path)
        await db.connect()
        llm = create_llm_client(config)
        provider = ArxivProvider()
        return cls(config, db, llm, provider)

    async def reconfigure(self, config: AgentConfig) -> None:
        """Rebuild LLM-dependent services after credential/model changes."""
        self.config = config
        # Services that captured the old config object must follow the new one.
        self.settings.config = config
        self.recommend.config = config
        self.llm = create_llm_client(config)
        self.scoring = ScoringService(self.llm, config, self.papers)
        self.search = SearchService(
            config, self.llm, self.provider, self.papers,
            self.search_repo, self.scoring,
        )
        self.chat = ChatService(self.llm, config, self.search, self.scoring, self.papers)

    async def close(self) -> None:
        await self.db.close()
