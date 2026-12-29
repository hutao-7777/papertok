import pytest
from fastapi.testclient import TestClient

from app.config import AgentConfig
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    cfg = AgentConfig.load(db_path=str(tmp_path / "t.db"), _env={"LLM_MODEL": "m1"})
    app = create_app(cfg)
    with TestClient(app) as c:
        yield c


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": "0.2.0"}


def test_settings_get_masked(client):
    res = client.get("/api/settings")
    assert res.status_code == 200
    body = res.json()
    assert "has_llm_api_key" in body
    assert body["llm_model"] == "m1"


def test_settings_put_rejects_unknown_key(client):
    res = client.put("/api/settings", json={"db_path": "/etc/passwd"})
    assert res.status_code == 400
    detail = res.json()["detail"]
    assert detail


def test_settings_put_malformed_json_returns_400(client):
    res = client.put(
        "/api/settings",
        content=b"not json",
        headers={"content-type": "application/json"},
    )
    assert res.status_code == 400
    assert res.json()["detail"]


def test_settings_put_and_get(client):
    res = client.put("/api/settings", json={"target_min": 25})
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert client.get("/api/settings").json()["target_min"] == "25"


def test_subscriptions_crud(client):
    res = client.post("/api/subscriptions", json={"keywords": ["diffusion"], "categories": ["cs.CL"]})
    assert res.status_code == 200
    sid = res.json()["id"]
    assert client.get("/api/subscriptions").json()[0]["id"] == sid
    assert client.put(f"/api/subscriptions/{sid}", json={"enabled": False}).status_code == 200
    assert client.delete(f"/api/subscriptions/{sid}").status_code == 200
    assert client.delete(f"/api/subscriptions/{sid}").status_code == 404


def test_missing_paper_404(client):
    res = client.get("/api/papers/does-not-exist")
    assert res.status_code == 404
    assert res.json()["detail"]


def test_export_404_when_no_papers(client):
    res = client.post("/api/export", json={"ids": ["missing"], "format": "json"})
    assert res.status_code == 404


def test_stats(client):
    res = client.get("/api/stats")
    assert res.status_code == 200
    assert set(res.json()) == {"total_searches", "total_likes", "total_bookmarks", "total_cached_papers"}


def test_recommend_cold_start_endpoint_shape(client):
    res = client.get("/api/recommend?limit=5")
    assert res.status_code == 200
    assert isinstance(res.json(), list)


def test_preference_records_event(client):
    res = client.post("/api/papers/x1/preference", json={"event_type": "like", "value": 1.0})
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert client.get("/api/stats").json()["total_likes"] == 1


def test_search_history_endpoint(client):
    res = client.get("/api/search/history")
    assert res.status_code == 200
    assert isinstance(res.json(), list)


def test_clear_preferences(client):
    client.post("/api/papers/x1/preference", json={"event_type": "like"})
    res = client.post("/api/settings/clear-preferences")
    assert res.status_code == 200
    assert res.json()["deleted"] == 1
    assert client.get("/api/stats").json()["total_likes"] == 0


def test_translate_titles_llm_error_maps_to_502(client):
    from app.infra.llm.base import LLMError

    services = client.app.state.services

    async def boom(titles):
        raise LLMError("upstream down")

    services.search.translate_titles = boom
    res = client.post(
        "/api/search/translate-titles",
        json={"titles": [{"arxiv_id": "a1", "title": "T"}]},
    )
    assert res.status_code == 502
    assert res.json()["detail"]


def test_preference_survives_profile_rebuild_failure(client):
    services = client.app.state.services

    async def boom():
        raise RuntimeError("rebuild exploded")

    services.profile.rebuild = boom
    res = client.post("/api/papers/a1/preference", json={"event_type": "like"})
    assert res.status_code == 200
    assert res.json()["ok"] is True
