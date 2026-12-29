"""Shared test fakes: scripted LLM and fake provider."""

from app.infra.sources.base import ProviderSearchResult, RetrievalCapabilities, SearchMetadata


class ScriptedLLM:
    """Returns scripted responses in order. Raises scripted exceptions as-is."""

    def __init__(self, responses: list):
        self.responses = list(responses)
        self.calls: list[list[dict]] = []

    async def chat(self, messages, temperature=0.3):
        self.calls.append(messages)
        if not self.responses:
            raise RuntimeError("no scripted response left")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    async def chat_stream(self, messages, temperature=0.3):
        text = await self.chat(messages, temperature)
        for ch in text:
            yield ch

    @property
    def last_response_info(self):
        return {"status": 200, "elapsed_ms": 1, "model": "fake", "attempts": 1}


class FakeProvider:
    """Fake arXiv provider. ``totals`` are consumed on relevance-lane calls."""

    def __init__(self, totals: list[int] | None = None, hits: list | None = None):
        self.totals = list(totals or [])
        self.hits = hits or []
        self.calls: list[dict] = []

    def retrieval_capabilities(self):
        return RetrievalCapabilities(source="arxiv", lanes=("relevance", "recent"), max_lane_limit=100)

    async def search(self, query, limit=50, page=0, lane="relevance"):
        self.calls.append({"query": query, "lane": lane, "page": page, "limit": limit})
        total = self.totals.pop(0) if (lane == "relevance" and self.totals) else 0
        return ProviderSearchResult(
            metadata=SearchMetadata(total=total, page=page + 1, limit=limit),
            hits=list(self.hits),
        )
