"""Settings routes: /api/settings"""

import time
from typing import Any

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

from ..config import AgentConfig
from ..llm.factory import create_llm_client
from ..agent.searcher import SearchAgent

router = APIRouter()

# Allowed keys for PUT /api/settings. Mass-assignment outside this list is rejected.
_ALLOWED_SETTINGS = {
    "llm_api_key", "llm_base_url", "llm_model", "llm_timeout_seconds",
    "llm_max_retries", "llm_provider", "quality_scoring_enabled",
    "quality_top_n", "target_min", "target_max", "max_iterations",
}

# Changing any of these requires recreating the LLM client / search agent.
_CREDENTIAL_KEYS = {
    "llm_api_key", "llm_base_url", "llm_model",
    "llm_timeout_seconds", "llm_max_retries", "llm_provider",
}


class TestLLMRequest(BaseModel):
    api_key: str = ""
    base_url: str | None = None
    model: str | None = None


@router.get("/settings")
async def get_settings(request: Request):
    """Get all settings. API key values are masked; ``has_<key>`` flags
    indicate whether a secret is configured."""
    db = request.app.state.db
    config: AgentConfig = request.app.state.config
    settings = await db.get_all_settings()
    masked: dict[str, str | bool] = {}
    for k, v in settings.items():
        if "api_key" in k.lower() or "token" in k.lower() or "secret" in k.lower():
            masked[k] = "***"
            masked[f"has_{k}"] = bool(v)
        else:
            masked[k] = v
    # Expose whether a secret is present via env var / DB, even if masked.
    if "has_llm_api_key" not in masked:
        masked["has_llm_api_key"] = bool(config.llm_api_key)
    # Ensure the current model is always visible.
    if "llm_model" not in masked:
        masked["llm_model"] = config.llm_model
    return masked


@router.put("/settings")
async def put_settings(request: Request):
    """Update multiple settings. Accepts flat key-value JSON body.

    Writes to the SQLite settings table and also updates the runtime
    ``app.state.config`` object.  If the LLM API key, base URL, or model
    changes, the LLM client and search agent are recreated so subsequent
    searches pick up the new credentials without a restart.
    """
    db = request.app.state.db
    config: AgentConfig = request.app.state.config
    body = await request.json()

    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")

    bad_keys = set(body) - _ALLOWED_SETTINGS
    if bad_keys:
        raise HTTPException(
            status_code=400,
            detail=f"不允许的配置项: {sorted(bad_keys)}",
        )

    # Validate all values before writing anything.
    converted: dict[str, Any] = {}
    for key, value in body.items():
        try:
            converted[key] = AgentConfig._convert_value(key, str(value))
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"配置值类型错误 ({key}): {exc}",
            )

    # Write atomically.
    for key, value in converted.items():
        await db.set_setting(key, str(value))
        if hasattr(config, key):
            setattr(config, key, value)

    # Recreate LLM client and search agent if credentials changed
    if _CREDENTIAL_KEYS & set(body.keys()):
        request.app.state.llm = create_llm_client(config)
        request.app.state.search_agent = SearchAgent(
            config, request.app.state.llm, request.app.state.provider, db
        )

    return {"ok": True}


@router.post("/settings/test-llm")
async def test_llm(req: TestLLMRequest, request: Request):
    """Test an LLM connection. Falls back to the saved API key if none provided."""
    from ..llm.deepseek import DeepSeekChatClient

    config: AgentConfig = request.app.state.config

    api_key = req.api_key or config.llm_api_key
    if not api_key:
        raise HTTPException(status_code=400, detail="未配置 API Key")

    class _TestConfig:
        llm_api_key = api_key
        llm_base_url = req.base_url or config.llm_base_url or "https://api.deepseek.com/v1"
        llm_model = req.model or config.llm_model or "deepseek-chat"
        llm_timeout_seconds = 30
        llm_max_retries = 1

    test_config = _TestConfig()
    client = DeepSeekChatClient(test_config)

    start = time.time()
    try:
        response = await client.chat(
            [{"role": "user", "content": "Hello"}], temperature=0.1
        )
        elapsed_ms = int((time.time() - start) * 1000)
        return {
            "ok": True,
            "model": test_config.llm_model,
            "elapsed_ms": elapsed_ms,
            "response": response[:200],
        }
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/settings/clear-preferences")
async def clear_preferences(request: Request):
    """Clear all user preference data and reset the profile."""
    db = request.app.state.db
    try:
        deleted = await db.clear_all_preferences()
        # Recreate recommender with fresh state
        from ..recommender.engine import RecommendationEngine
        request.app.state.recommender = RecommendationEngine(
            request.app.state.config, db
        )
        return {"ok": True, "deleted": deleted}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
