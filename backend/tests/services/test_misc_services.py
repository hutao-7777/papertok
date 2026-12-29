import json

import pytest

from app.config import AgentConfig
from app.domain.models import PaperRecord
from app.errors import InvalidInputError, NotFoundError
from app.infra.db.database import Database
from app.infra.db.repositories import PapersRepo, SettingsRepo, SubscriptionsRepo
from app.services.chat_service import ChatService
from app.services.export_service import ExportService
from app.services.scheduler import SubscriptionScheduler
from app.services.settings_service import SettingsService
from app.services.subscription_service import SubscriptionService
from tests.services.fakes import FakeProvider, ScriptedLLM


@pytest.fixture
async def env(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield {
        "papers": PapersRepo(db),
        "subs": SubscriptionsRepo(db),
        "settings": SettingsRepo(db),
    }
    await db.close()


PAPER = {"arxiv_id": "a1", "title": "T", "authors": [{"name": "Ada"}], "abstract": "",
         "year": 2024, "primary_category": "cs.CL", "categories": ["cs.CL"], "raw": {}}


async def test_subscription_service_crud(env):
    svc = SubscriptionService(env["subs"])
    sid = await svc.create(["kw"], ["cs.CL"], "daily")
    assert (await svc.list_all())[0]["id"] == sid
    assert (await svc.get(sid))["keywords"] == ["kw"]
    await svc.update(sid, {"enabled": False})
    assert (await svc.get(sid))["enabled"] is False
    with pytest.raises(InvalidInputError):
        await svc.update(sid, {})
    with pytest.raises(NotFoundError):
        await svc.update(999, {"enabled": True})
    await svc.delete(sid)
    with pytest.raises(NotFoundError):
        await svc.get(sid)


async def test_scheduler_check_all_caches_papers(env):
    await env["subs"].create(["diffusion"], [], "daily")
    provider = FakeProvider(hits=[
        PaperRecord(uid="arxiv:n1", arxiv_id="n1", title="New Paper"),
    ])
    sched = SubscriptionScheduler(env["subs"], env["papers"], provider)
    res = await sched.check_all()
    assert list(res.values()) == [1]
    assert provider.calls[0]["lane"] == "recent"
    assert (await env["papers"].get("n1")) is not None
    sub = (await env["subs"].list_all())[0]
    assert sub["last_run"] is not None


async def test_export_service(env):
    await env["papers"].save_metadata(PAPER)
    svc = ExportService(env["papers"])
    content, mime = await svc.export(["a1"], "json")
    assert "application/json" in mime
    assert json.loads(content)[0]["arxiv_id"] == "a1"
    with pytest.raises(NotFoundError):
        await svc.export(["missing"], "json")
    with pytest.raises(InvalidInputError):
        await svc.export(["a1"], "xml")


async def test_settings_service_masks_and_updates(env):
    cfg = AgentConfig.load(_env={"LLM_MODEL": "m1"})
    calls = []

    async def reconfigure(c):
        calls.append(c.llm_model)

    svc = SettingsService(cfg, env["settings"], reconfigure)
    await env["settings"].set("llm_api_key", "sk-secret")
    masked = await svc.get_masked()
    assert masked["llm_api_key"] == "***"
    assert masked["has_llm_api_key"] is True
    await svc.update({"llm_model": "m2"})
    assert cfg.llm_model == "m2"
    assert calls == ["m2"]
    await svc.update({"target_min": "30"})
    assert cfg.target_min == 30
    assert calls == ["m2"]  # non-credential change does not reconfigure
    with pytest.raises(InvalidInputError):
        await svc.update({"db_path": "/etc/passwd"})
    with pytest.raises(InvalidInputError):
        await svc.update({"target_min": "abc"})


async def test_settings_service_rejects_bad_bool_and_masked_sentinel(env):
    cfg = AgentConfig.load(_env={"LLM_MODEL": "m1"})
    calls = []

    async def reconfigure(c):
        calls.append(c.llm_model)

    svc = SettingsService(cfg, env["settings"], reconfigure)
    await env["settings"].set("llm_api_key", "sk-secret")
    cfg.llm_api_key = "sk-secret"

    # A non-boolean value for a bool setting must be rejected, not coerced to False.
    with pytest.raises(InvalidInputError):
        await svc.update({"quality_scoring_enabled": "abc"})
    assert cfg.quality_scoring_enabled is True  # unchanged
    await svc.update({"quality_scoring_enabled": "false"})
    assert cfg.quality_scoring_enabled is False
    # Surrounding whitespace is normalized, not silently coerced to False.
    await svc.update({"quality_scoring_enabled": " true "})
    assert cfg.quality_scoring_enabled is True

    # The masked sentinel read back from get_masked() means "unchanged".
    await svc.update({"llm_api_key": "***"})
    assert await env["settings"].get("llm_api_key") == "sk-secret"
    assert cfg.llm_api_key == "sk-secret"
    assert calls == []
    # A real new key is persisted and triggers reconfiguration.
    await svc.update({"llm_api_key": "sk-new"})
    assert await env["settings"].get("llm_api_key") == "sk-new"
    assert cfg.llm_api_key == "sk-new"
    assert calls == ["m1"]


async def test_chat_service_tool_call_roundtrip(env):
    cfg = AgentConfig.load(_env={})

    class FakeSearch:
        async def run(self, question, emit=None):
            return {"ranked": [{"arxiv_id": "a1", "title": "T", "authors": [], "year": 2024,
                                "abstract": "A", "quality_score": None}], "total": 1}

    class FakeScoring:
        async def rescore(self, criterion, papers, emit=None):
            return {}

    llm = ScriptedLLM([
        'Let me search.\n[TOOL:search_papers] {"query": "diffusion"} [/TOOL]',
        "Here are the results.",
    ])
    svc = ChatService(llm, cfg, FakeSearch(), FakeScoring(), env["papers"])
    events: list[dict] = []

    async def emit(e):
        events.append(e)

    await svc.run([{"role": "user", "content": "find papers"}], [], emit)
    types = [e["type"] for e in events]
    assert "text_delta" in types
    assert "tool_call" in types
    assert "tool_result" in types
    assert types[-1] == "done"
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["result"]["papers"][0]["arxiv_id"] == "a1"


def test_chat_service_parse_tool_calls():
    svc = ChatService.__new__(ChatService)
    calls = svc.parse_tool_calls('x [TOOL:search_papers] {"query": "q"} [/TOOL] y')
    assert calls[0][0] == "search_papers"
    assert calls[0][1] == {"query": "q"}
    assert ChatService.parse_tool_calls("no tools") == []


async def test_chat_service_tool_results_use_valid_openai_roles(env):
    """A role="tool" message without tool_call_id is rejected by OpenAI-compatible APIs."""
    cfg = AgentConfig.load(_env={})

    class FakeSearch:
        async def run(self, question, emit=None):
            return {"ranked": [{"arxiv_id": "a1", "title": "T", "authors": [], "year": 2024,
                                "abstract": "A", "quality_score": None}], "total": 1}

    class FakeScoring:
        async def rescore(self, criterion, papers, emit=None):
            return {}

    llm = ScriptedLLM([
        'Searching.\n[TOOL:search_papers] {"query": "diffusion"} [/TOOL]',
        "Final answer.",
    ])
    svc = ChatService(llm, cfg, FakeSearch(), FakeScoring(), env["papers"])
    events: list[dict] = []

    async def emit(e):
        events.append(e)

    await svc.run([{"role": "user", "content": "find papers"}], [], emit)

    # Two LLM calls: round 1 (tool call) and round 2 (final answer).
    assert len(llm.calls) == 2
    second_round_messages = llm.calls[1]
    assert all(m["role"] != "tool" for m in second_round_messages)
    # The tool result must still be fed back to the model.
    assert any("a1" in m["content"] for m in second_round_messages[1:])
    assert events[-1]["type"] == "done"
