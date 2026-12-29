from app.domain import query


def test_validate_accepts_standard_query():
    q = 'all:"diffusion model" AND cat:cs.CV'
    assert query.validate_arxiv_query(q) == q


def test_validate_normalizes_whitespace():
    assert query.validate_arxiv_query('  all:foo   AND   ti:"bar baz" ') == 'all:foo AND ti:"bar baz"'


def test_validate_rejects_unknown_prefix():
    assert query.validate_arxiv_query("foo:bar AND cat:cs.CV") is None


def test_validate_rejects_unprefixed_query():
    assert query.validate_arxiv_query("find papers about transformers") is None
    assert query.validate_arxiv_query('"diffusion model"') is None


def test_validate_rejects_unbalanced_quotes():
    assert query.validate_arxiv_query('all:"unterminated') is None


def test_validate_rejects_unbalanced_parens():
    assert query.validate_arxiv_query("(all:a OR all:b") is None


def test_validate_rejects_trailing_operator():
    assert query.validate_arxiv_query("all:a AND") is None
    assert query.validate_arxiv_query("OR all:a") is None


def test_validate_rejects_empty_and_oversized():
    assert query.validate_arxiv_query("   ") is None
    assert query.validate_arxiv_query("all:" + "a" * 600) is None


def test_validate_ignores_prefix_inside_quotes():
    assert query.validate_arxiv_query('all:"foo:bar baz"') == 'all:"foo:bar baz"'


def test_build_fallback_query_single_and_multi():
    assert query.build_fallback_query(["diffusion model"]) == 'all:"diffusion model"'
    assert query.build_fallback_query(["a", "b"]) == 'all:"a" AND all:"b"'


def test_build_fallback_query_escapes_quotes_and_caps_terms():
    assert query.build_fallback_query(['a"b']) == 'all:"a b"'
    many = ["k1", "k2", "k3", "k4", "k5", "k6"]
    out = query.build_fallback_query(many)
    assert out.count("all:") == 5


def test_build_fallback_query_empty():
    assert query.build_fallback_query([]) == ""
    assert query.build_fallback_query(["  "]) == ""


def test_escape_term():
    assert query.escape_term('hello "world"') == "hello world"
