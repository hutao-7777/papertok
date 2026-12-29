import pytest

from app.config import AgentConfig
from app.infra.llm.base import LLMError
from app.infra.llm.factory import create_llm_client
from app.infra.llm.openai_compat import OpenAICompatClient


def test_factory_returns_client(tmp_path):
    cfg = AgentConfig.load(db_path=str(tmp_path / "s.db"), _env={"LLM_MODEL": "m1", "LLM_BASE_URL": "https://x/v1"})
    client = create_llm_client(cfg)
    assert isinstance(client, OpenAICompatClient)


@pytest.mark.asyncio
async def test_missing_api_key_raises_llm_error(tmp_path):
    cfg = AgentConfig.load(db_path=str(tmp_path / "s.db"), _env={"LLM_MODEL": "m1"})
    client = create_llm_client(cfg)
    with pytest.raises(LLMError):
        await client.chat([{"role": "user", "content": "hi"}])


def test_last_response_info_shape(tmp_path):
    cfg = AgentConfig.load(db_path=str(tmp_path / "s.db"), _env={"LLM_MODEL": "m1"})
    info = create_llm_client(cfg).last_response_info
    assert set(info) == {"status", "elapsed_ms", "model", "attempts"}
