import pytest

from app.config import AgentConfig
from app.services.container import AppServices


@pytest.fixture
async def services(tmp_path):
    cfg = AgentConfig.load(db_path=str(tmp_path / "t.db"), _env={})
    svc = await AppServices.create(cfg)
    yield svc
    await svc.close()


async def test_container_wires_everything(services):
    assert services.search is not None
    assert services.scoring is not None
    assert services.chat is not None
    assert services.scheduler is not None
    assert services.settings.reconfigure.__self__ is services


async def test_reconfigure_rebuilds_llm_dependent_services(services):
    old_llm = services.llm
    old_search = services.search
    services.config.llm_model = "new-model"
    await services.reconfigure(services.config)
    assert services.llm is not old_llm
    assert services.search is not old_search
    assert services.search.scoring is services.scoring


async def test_reconfigure_keeps_provider_and_repos(services):
    provider = services.provider
    papers = services.papers
    await services.reconfigure(services.config)
    assert services.provider is provider
    assert services.papers is papers
