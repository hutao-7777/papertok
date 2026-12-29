"""Settings routes: /api/settings*"""

from fastapi import APIRouter, Request

from ..deps import get_services
from ..schemas import TestLLMRequest

router = APIRouter()


@router.get("/settings")
async def get_settings(request: Request):
    return await get_services(request).settings.get_masked()


@router.put("/settings")
async def put_settings(request: Request):
    services = get_services(request)
    body = await request.json()
    await services.settings.update(body)
    return {"ok": True}


@router.post("/settings/test-llm")
async def test_llm(req: TestLLMRequest, request: Request):
    services = get_services(request)
    return await services.settings.test_llm(req.api_key, req.base_url, req.model)


@router.post("/settings/clear-preferences")
async def clear_preferences(request: Request):
    services = get_services(request)
    deleted = await services.profile.clear()
    return {"ok": True, "deleted": deleted}
