"""Export routes: /api/export"""

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel

router = APIRouter()


class ExportRequest(BaseModel):
    ids: list[str]
    format: str  # "bibtex", "csv", or "json"


@router.post("/export")
async def export_papers(req: ExportRequest, request: Request):
    """Export papers in the requested format."""
    from ..export import export_papers as do_export

    db = request.app.state.db
    papers = await db.get_cached_papers(req.ids)

    if not papers:
        raise HTTPException(status_code=404, detail="未找到指定论文")

    # Convert dict values to ordered list matching the ids order
    ordered = [papers[aid] for aid in req.ids if aid in papers]
    if not ordered:
        raise HTTPException(status_code=404, detail="未找到指定论文")

    try:
        content, mime_type = do_export(ordered, req.format)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return Response(content=content, media_type=mime_type)
