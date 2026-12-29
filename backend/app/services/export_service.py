"""Export service: fetch papers and format them."""

from __future__ import annotations

from ..domain import export as export_domain
from ..errors import InvalidInputError, NotFoundError
from ..infra.db.repositories import PapersRepo


class ExportService:
    def __init__(self, papers: PapersRepo):
        self.papers = papers

    async def export(self, ids: list[str], fmt: str) -> tuple[str, str]:
        found = await self.papers.get_many(ids)
        ordered = [found[aid] for aid in ids if aid in found]
        if not ordered:
            raise NotFoundError("未找到指定论文")
        try:
            return export_domain.export_papers(ordered, fmt)
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from exc
