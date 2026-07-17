"""Settings routes: /api/settings"""

import time
from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter()


class SettingsUpdate(BaseModel):
    settings: dict[str, str]


class TestLLMRequest(BaseModel):
    api_key: str
    base_url: str | None = None
    model: str | None = None


@router.get("/settings")
async def get_settings(request: Request):
    """Get all settings. API key values are masked."""
    db = request.app.state.db
    settings = await db.get_all_settings()
    # Mask any key that looks like an API key
    masked = {}
    for k, v in settings.items():
        if "api_key" in k.lower() or "token" in k.lower() or "secret" in k.lower():
            masked[k] = "***"
            masked[f"has_{k}"] = True if v else False
        else:
            masked[k] = v
    return masked


@router.put("/settings")
async def update_settings(req: SettingsUpdate, request: Request):
    """Update multiple settings."""
    db = request.app.state.db
    for key, value in req.settings.items():
        await db.set_setting(key, str(value))
    return {"ok": True}


@router.post("/settings/test-llm")
async def test_llm(req: TestLLMRequest, request: Request):
    """Test an LLM connection with the provided credentials."""
    from ..llm.base import LLMClient
    from ..llm.deepseek import DeepSeekChatClient

    # Create a temporary config-like object for the test client
    class _TestConfig:
        llm_api_key = req.api_key
        llm_base_url = req.base_url or "https://api.deepseek.com/v1"
        llm_model = req.model or "deepseek-chat"
        llm_timeout_seconds = 30
        llm_max_retries = 1

    config = _TestConfig()
    client = DeepSeekChatClient(config)

    start = time.time()
    try:
        response = await client.chat(
            [{"role": "user", "content": "Hello"}], temperature=0.1
        )
        elapsed_ms = int((time.time() - start) * 1000)
        return {
            "ok": True,
            "model": config.llm_model,
            "elapsed_ms": elapsed_ms,
            "response": response[:200],
        }
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        return {
            "ok": False,
            "model": config.llm_model,
            "elapsed_ms": elapsed_ms,
            "error": str(e),
        }
