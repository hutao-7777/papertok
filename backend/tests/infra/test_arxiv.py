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
