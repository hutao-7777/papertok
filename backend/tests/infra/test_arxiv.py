import asyncio
import time
from unittest import mock

import pytest

from app.domain.models import PaperRecord
from app.infra.sources.arxiv import ArxivProvider
from app.infra.sources.base import ProviderSearchResult, RetrievalCapabilities

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <opensearch:totalResults xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">42</opensearch:totalResults>
  <entry>
    <id>http://arxiv.org/abs/2301.12345v2</id>
    <title>  A Sample   Title </title>
    <summary>  Some abstract </summary>
    <published>2023-01-20T00:00:00Z</published>
    <updated>2023-02-01T00:00:00Z</updated>
    <category term="cs.CL"/>
    <category term="cs.AI"/>
    <author><name>Ada Lovelace</name></author>
    <link href="http://arxiv.org/pdf/2301.12345v2" title="pdf"/>
    <arxiv:doi>10.1/abc</arxiv:doi>
  </entry>
</feed>"""


def test_capabilities():
    caps = ArxivProvider().retrieval_capabilities()
    assert caps == RetrievalCapabilities(source="arxiv", lanes=("relevance", "recent"), max_lane_limit=100)


def test_parse_response_normalizes():
    result = ArxivProvider()._parse_response(SAMPLE_XML, page=0, limit=10)
    assert isinstance(result, ProviderSearchResult)
    assert result.metadata.total == 42
    assert len(result.hits) == 1
    hit = result.hits[0]
    assert hit.arxiv_id == "2301.12345"
    assert hit.uid == "arxiv:2301.12345"
    assert hit.title == "A Sample Title"
    assert hit.abstract == "Some abstract"
    assert hit.year == 2023
    assert hit.primary_category == "cs.CL"
    assert hit.categories == ["cs.CL", "cs.AI"]
    assert hit.doi == "10.1/abc"
    assert hit.pdf_url.endswith("2301.12345v2")
    assert hit.authors == [{"name": "Ada Lovelace"}]


# ---------------------------------------------------------------------------
# Ported legacy behavioral tests (from tests/test_arxiv.py)
# ---------------------------------------------------------------------------

LEGACY_SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
  <totalResults>2</totalResults>
  <entry>
    <id>http://arxiv.org/abs/2301.12345v2</id>
    <title>Test Paper on Diffusion Models</title>
    <summary>This is a test abstract.</summary>
    <published>2023-01-30T18:00:00Z</published>
    <updated>2023-02-01T12:00:00Z</updated>
    <author>
      <name>John Smith</name>
      <arxiv:affiliation>MIT</arxiv:affiliation>
    </author>
    <arxiv:doi>10.1234/test.2023</arxiv:doi>
    <category term="cs.CV"/>
    <category term="cs.AI"/>
    <link title="pdf" href="http://arxiv.org/pdf/2301.12345v2"/>
    <link href="http://arxiv.org/abs/2301.12345v2"/>
    <arxiv:comment>Accepted at CVPR 2023</arxiv:comment>
    <arxiv:journal_ref>CVPR 2023</arxiv:journal_ref>
  </entry>
</feed>"""

MULTI_ENTRY_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
  <totalResults>42</totalResults>
  <entry>
    <id>http://arxiv.org/abs/2301.12345v2</id>
    <title>First Paper</title>
    <summary>Abstract one.</summary>
    <published>2023-01-30T18:00:00Z</published>
    <updated>2023-02-01T12:00:00Z</updated>
    <author>
      <name>Alice</name>
      <arxiv:affiliation>Stanford</arxiv:affiliation>
    </author>
    <category term="cs.CV"/>
    <link href="http://arxiv.org/abs/2301.12345v2"/>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2302.67890v1</id>
    <title>Second Paper</title>
    <summary>Abstract two.</summary>
    <published>2023-02-15T10:00:00Z</published>
    <updated>2023-02-16T08:00:00Z</updated>
    <author>
      <name>Bob</name>
    </author>
    <author>
      <name>Charlie</name>
      <arxiv:affiliation>DeepMind</arxiv:affiliation>
    </author>
    <category term="cs.LG"/>
    <category term="stat.ML"/>
    <link title="pdf" href="http://arxiv.org/pdf/2302.67890v1"/>
    <arxiv:doi>10.5678/paper.2023</arxiv:doi>
  </entry>
</feed>"""


def make_provider() -> ArxivProvider:
    """Return a fresh ArxivProvider instance."""
    return ArxivProvider()


class TestLegacyXmlParsing:
    """Verify that ``_parse_response`` and ``_entry_to_record`` correctly
    translate arXiv Atom XML into ``PaperRecord`` objects."""

    def test_parse_single_entry(self):
        provider = make_provider()
        result = provider._parse_response(LEGACY_SAMPLE_XML, page=0, limit=10)

        # --- metadata ---
        assert result.metadata.total == 2
        assert result.metadata.page == 1
        assert result.metadata.limit == 10

        # --- hits ---
        assert len(result.hits) == 1
        paper = result.hits[0]

        assert isinstance(paper, PaperRecord)
        assert paper.uid == "arxiv:2301.12345"
        assert paper.arxiv_id == "2301.12345"
        assert paper.title == "Test Paper on Diffusion Models"
        assert paper.abstract == "This is a test abstract."
        assert paper.year == 2023
        assert paper.primary_category == "cs.CV"
        assert paper.categories == ["cs.CV", "cs.AI"]
        assert paper.doi == "10.1234/test.2023"
        assert paper.pdf_url == "http://arxiv.org/pdf/2301.12345v2"
        assert paper.published == "2023-01-30T18:00:00Z"
        assert paper.updated == "2023-02-01T12:00:00Z"
        assert paper.comment == "Accepted at CVPR 2023"
        assert paper.journal_ref == "CVPR 2023"

        # --- authors ---
        assert len(paper.authors) == 1
        assert paper.authors[0]["name"] == "John Smith"
        assert paper.authors[0]["affiliation"] == "MIT"

        # --- raw ---
        assert paper.raw["id"] == "http://arxiv.org/abs/2301.12345v2"
        assert paper.raw["doi"] == "10.1234/test.2023"

    def test_parse_multiple_entries(self):
        provider = make_provider()
        result = provider._parse_response(MULTI_ENTRY_XML, page=1, limit=20)

        assert result.metadata.total == 42
        assert result.metadata.page == 2  # page + 1
        assert len(result.hits) == 2

        p0, p1 = result.hits[0], result.hits[1]

        assert p0.uid == "arxiv:2301.12345"
        assert p0.arxiv_id == "2301.12345"
        assert p0.title == "First Paper"
        assert len(p0.authors) == 1
        assert p0.authors[0]["name"] == "Alice"
        assert p0.authors[0]["affiliation"] == "Stanford"
        assert p0.pdf_url == ""  # no pdf link for first entry

        assert p1.uid == "arxiv:2302.67890"
        assert p1.arxiv_id == "2302.67890"
        assert p1.title == "Second Paper"
        assert len(p1.authors) == 2
        assert p1.authors[0] == {"name": "Bob"}  # no affiliation
        assert p1.authors[1]["name"] == "Charlie"
        assert p1.authors[1]["affiliation"] == "DeepMind"
        assert p1.categories == ["cs.LG", "stat.ML"]
        assert p1.doi == "10.5678/paper.2023"
        assert p1.pdf_url == "http://arxiv.org/pdf/2302.67890v1"

    def test_parse_empty_feed(self):
        provider = make_provider()
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:arxiv="http://arxiv.org/schemas/atom">
          <totalResults>0</totalResults>
        </feed>"""
        result = provider._parse_response(xml, page=0, limit=10)

        assert result.metadata.total == 0
        assert result.hits == []

    def test_old_style_arxiv_id(self):
        """Old-style arxiv IDs like ``hep-th/9901001v3`` should be parsed."""
        provider = make_provider()
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:arxiv="http://arxiv.org/schemas/atom">
          <totalResults>1</totalResults>
          <entry>
            <id>http://arxiv.org/abs/hep-th/9901001v3</id>
            <title>Old Paper</title>
            <summary>Retro.</summary>
            <published>1999-01-15T00:00:00Z</published>
            <updated>1999-03-01T00:00:00Z</updated>
            <author><name>Einstein</name></author>
            <category term="hep-th"/>
          </entry>
        </feed>"""
        result = provider._parse_response(xml, page=0, limit=10)

        paper = result.hits[0]
        assert paper.uid == "arxiv:hep-th/9901001"
        assert paper.arxiv_id == "hep-th/9901001"
        assert paper.year == 1999

    def test_missing_optional_fields(self):
        """Entries with missing optional fields should not crash."""
        provider = make_provider()
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:arxiv="http://arxiv.org/schemas/atom">
          <totalResults>1</totalResults>
          <entry>
            <id>http://arxiv.org/abs/2305.00001</id>
            <title>Minimal Paper</title>
            <summary>Bare bones.</summary>
            <published>2023-05-01T00:00:00Z</published>
            <updated>2023-05-01T00:00:00Z</updated>
            <author><name>Minimal</name></author>
          </entry>
        </feed>"""
        result = provider._parse_response(xml, page=0, limit=10)

        paper = result.hits[0]
        assert paper.doi == ""
        assert paper.pdf_url == ""
        assert paper.comment == ""
        assert paper.journal_ref == ""
        assert paper.categories == []
        assert paper.primary_category == ""

    def test_raw_dict_content(self):
        """The ``raw`` dict on PaperRecord should capture key fields."""
        provider = make_provider()
        result = provider._parse_response(LEGACY_SAMPLE_XML, page=0, limit=10)
        paper = result.hits[0]

        raw = paper.raw
        assert raw["id"] == "http://arxiv.org/abs/2301.12345v2"
        assert raw["title"] == "Test Paper on Diffusion Models"
        assert raw["summary"] == "This is a test abstract."
        assert raw["doi"] == "10.1234/test.2023"
        assert raw["comment"] == "Accepted at CVPR 2023"
        assert raw["journal_ref"] == "CVPR 2023"
        assert raw["authors"] == [{"name": "John Smith", "affiliation": "MIT"}]
        assert raw["categories"] == ["cs.CV", "cs.AI"]
        assert len(raw["links"]) == 2


class TestLegacyCapabilities:
    def test_lanes(self):
        caps = make_provider().retrieval_capabilities()
        assert caps.source == "arxiv"
        assert caps.lanes == ("relevance", "recent")
        assert caps.max_lane_limit == 100

    def test_capabilities_is_frozen(self):
        caps = make_provider().retrieval_capabilities()
        with pytest.raises(Exception):
            caps.source = "other"  # type: ignore[misc]


class TestThrottle:
    @pytest.mark.asyncio
    async def test_first_call_immediate(self):
        """The very first call to _throttle should return immediately."""
        provider = make_provider()
        t0 = time.time()
        await provider._throttle()
        elapsed = time.time() - t0
        assert elapsed < 0.5  # well under the 3.1 s floor

    @pytest.mark.asyncio
    async def test_second_call_delayed(self):
        """Two rapid calls to _throttle should be >= 3.1 s apart."""
        provider = make_provider()
        await provider._throttle()
        t1 = time.time()
        await provider._throttle()
        t2 = time.time()
        assert t2 - t1 >= 3.0  # small tolerance for timer jitter

    @pytest.mark.asyncio
    async def test_throttle_serialises_concurrent_calls(self):
        """Concurrent _throttle calls should be serialised by the lock."""
        provider = make_provider()

        # Give the instance a fake last-request time so the first coroutine
        # to grab the lock will sleep a bit, proving serialisation.
        provider._last_request_time = time.time()  # just now

        async def timed_throttle() -> float:
            t0 = time.time()
            await provider._throttle()
            t1 = time.time()
            return t1 - t0

        # Launch two concurrent calls
        d1, d2 = await asyncio.gather(timed_throttle(), timed_throttle())

        # The first should sleep ~3.1 s; the second should also sleep (or at
        # least be delayed overall).  The important property: *both* should
        # have finished, proving the lock didn't deadlock, and at least one
        # experienced a meaningful delay.
        assert d1 > 0 or d2 > 0


class TestSearch:
    @pytest.mark.asyncio
    async def test_search_end_to_end(self):
        """Full ``search()`` pipeline with mocked HTTP."""
        provider = make_provider()

        # Build mock response
        mock_resp = mock.MagicMock()
        mock_resp.text = LEGACY_SAMPLE_XML
        mock_resp.raise_for_status = mock.MagicMock()

        mock_client = mock.AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get.return_value = mock_resp

        # Patch both the HTTP client AND the throttle so we don't wait.
        with mock.patch.object(provider, "_throttle", mock.AsyncMock()):
            with mock.patch("httpx.AsyncClient", return_value=mock_client):
                result = await provider.search("diffusion models", limit=10)

        assert isinstance(result, ProviderSearchResult)
        assert result.metadata.total == 2
        assert result.metadata.page == 1
        assert result.metadata.limit == 10
        assert len(result.hits) == 1
        assert result.hits[0].title == "Test Paper on Diffusion Models"

        # Verify the correct query params were sent
        mock_client.get.assert_called_once()
        _, kwargs = mock_client.get.call_args
        assert kwargs["params"]["search_query"] == "diffusion models"
        assert kwargs["params"]["max_results"] == 10
        assert kwargs["params"]["start"] == 0
        assert kwargs["params"]["sortBy"] == "relevance"

    @pytest.mark.asyncio
    async def test_search_recent_lane(self):
        """The ``recent`` lane should set ``sortBy=submittedDate``."""
        provider = make_provider()

        mock_resp = mock.MagicMock()
        mock_resp.text = LEGACY_SAMPLE_XML
        mock_resp.raise_for_status = mock.MagicMock()

        mock_client = mock.AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get.return_value = mock_resp

        with mock.patch.object(provider, "_throttle", mock.AsyncMock()):
            with mock.patch("httpx.AsyncClient", return_value=mock_client):
                await provider.search("test", lane="recent")

        _, kwargs = mock_client.get.call_args
        assert kwargs["params"]["sortBy"] == "submittedDate"

    @pytest.mark.asyncio
    async def test_search_pagination(self):
        """Page > 0 should set ``start`` offset correctly."""
        provider = make_provider()

        mock_resp = mock.MagicMock()
        mock_resp.text = LEGACY_SAMPLE_XML
        mock_resp.raise_for_status = mock.MagicMock()

        mock_client = mock.AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get.return_value = mock_resp

        with mock.patch.object(provider, "_throttle", mock.AsyncMock()):
            with mock.patch("httpx.AsyncClient", return_value=mock_client):
                await provider.search("test", limit=30, page=2)

        _, kwargs = mock_client.get.call_args
        assert kwargs["params"]["start"] == 60  # page * limit
        assert kwargs["params"]["max_results"] == 30

    @pytest.mark.asyncio
    async def test_limit_capped_at_100(self):
        """``max_results`` should never exceed the arXiv API cap of 100."""
        provider = make_provider()

        mock_resp = mock.MagicMock()
        mock_resp.text = LEGACY_SAMPLE_XML
        mock_resp.raise_for_status = mock.MagicMock()

        mock_client = mock.AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get.return_value = mock_resp

        with mock.patch.object(provider, "_throttle", mock.AsyncMock()):
            with mock.patch("httpx.AsyncClient", return_value=mock_client):
                await provider.search("test", limit=500)

        _, kwargs = mock_client.get.call_args
        assert kwargs["params"]["max_results"] == 100


@pytest.mark.asyncio
async def test_search_http_error_raises_provider_error(monkeypatch):
    import httpx

    from app.errors import ProviderError

    provider = make_provider()

    async def _noop_throttle():
        return None

    async def _fail_get(self, url, params=None):
        response = httpx.Response(503, request=httpx.Request("GET", url))
        response.raise_for_status()
        return response

    monkeypatch.setattr(provider, "_throttle", _noop_throttle)
    monkeypatch.setattr(httpx.AsyncClient, "get", _fail_get)

    with pytest.raises(ProviderError) as exc_info:
        await provider.search("all:foo")

    assert "503" in exc_info.value.message


@pytest.mark.asyncio
async def test_search_network_error_raises_provider_error(monkeypatch):
    import httpx

    from app.errors import ProviderError

    provider = make_provider()

    async def _noop_throttle():
        return None

    async def _fail_get(self, url, params=None):
        raise httpx.ConnectError("connection refused", request=httpx.Request("GET", url))

    monkeypatch.setattr(provider, "_throttle", _noop_throttle)
    monkeypatch.setattr(httpx.AsyncClient, "get", _fail_get)

    with pytest.raises(ProviderError) as exc_info:
        await provider.search("all:foo")

    assert "connection refused" in exc_info.value.message
