"""Export routes: /api/export"""

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ..deps import get_services
from ..schemas import ExportRequest

router = APIRouter()


@router.post("/export")
async def export_papers(req: ExportRequest, request: Request):
    services = get_services(request)
    content, mime_type = await services.export.export(req.ids, req.format)
    return Response(
        content=content,
        media_type=mime_type,
        headers={"Content-Disposition": f'attachment; filename="papers.{req.format}"'},
    )
