from app.domain.scoring import build_scoring_messages, parse_scores


def test_parse_scores_valid_and_fenced():
    raw = ('```json\n[{"arxiv_id": "2301.00001", "quality_score": 8, '
           '"reasoning": "good", "novelty": 7, "rigor": 8, "impact": 9}]\n```')
    out = parse_scores(raw)
    assert out["2301.00001"].quality_score == 8.0
    assert out["2301.00001"].reasoning == "good"
    assert out["2301.00001"].impact == 9.0


def test_parse_scores_clamps_and_skips_invalid():
    raw = '[{"arxiv_id": "a", "quality_score": 99}, {"arxiv_id": "", "quality_score": 5}, {"arxiv_id": "b", "quality_score": "x"}]'
    out = parse_scores(raw)
    assert out["a"].quality_score == 10.0
    assert "b" not in out
    assert "" not in out


def test_parse_scores_trailing_second_bracketed_block():
    raw = ('[{"arxiv_id": "2301.00001", "quality_score": 8, "reasoning": "good"}]'
           '\n[1]')
    out = parse_scores(raw)
    assert out["2301.00001"].quality_score == 8.0
    assert out["2301.00001"].reasoning == "good"


def test_parse_scores_two_arrays_returns_first():
    raw = ('[{"arxiv_id": "a", "quality_score": 7}]\n'
           '[{"arxiv_id": "b", "quality_score": 3}]')
    out = parse_scores(raw)
    assert out["a"].quality_score == 7.0
    assert "b" not in out


def test_parse_scores_garbage_returns_empty():
    assert parse_scores("no json here") == {}
    assert parse_scores("[not json") == {}
    assert parse_scores('{"arxiv_id": "a"}') == {}


def test_build_scoring_messages_shape():
    paper = {"arxiv_id": "a", "title": "T", "authors": [{"name": "Ada"}], "abstract": "x" * 500, "year": 2024, "primary_category": "cs.CL"}
    msgs = build_scoring_messages("question", [paper])
    assert msgs[0]["role"] == "system"
    assert "研究问题: question" in msgs[1]["content"]
    assert "arxiv_id: a" in msgs[1]["content"]
    assert "x" * 201 not in msgs[1]["content"]
