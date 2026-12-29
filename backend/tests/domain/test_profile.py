from datetime import datetime, timezone

from app.domain.profile import build_profile_data, compute_weight


def test_compute_weight_basic_and_decay():
    assert compute_weight("like", 1.0, 100) == 1.0  # no decay
    assert compute_weight("dislike", 1.0, 100) == -0.5
    w = compute_weight("view", 1.0, 7)
    assert abs(w - 0.2) < 1e-6  # 0.4 * 0.5 after one half-life


def test_compute_weight_unknown_event():
    assert compute_weight("unknown", 1.0, 1) == 0.0


def _paper(cats, title="quantum computing", year=2023, q=None):
    return {
        "arxiv_id": "1",
        "categories": cats,
        "title": title,
        "abstract": "",
        "year": year,
        "quality_score": q,
    }


def test_build_profile_data_aggregates():
    now = datetime.now(timezone.utc)
    events = [
        {"arxiv_id": "1", "event_type": "like", "value": 1.0, "created_at": now.isoformat()},
        {"arxiv_id": "1", "event_type": "like", "value": 1.0, "created_at": now.isoformat()},
    ]
    papers = {"1": _paper(["cs.CL", "cs.AI"], q=8.0)}
    data = build_profile_data(events, papers, now=now)
    assert abs(data["top_categories"]["cs.CL"] - 0.5) < 1e-6
    assert "quantum" in data["top_keywords"]
    assert data["preferred_years"] == [2023]
    assert data["quality_threshold"] == 8.0
    assert data["total_interactions"] == 2


def test_build_profile_data_dislike_subtracts():
    now = datetime.now(timezone.utc)
    events = [{"arxiv_id": "1", "event_type": "dislike", "value": 1.0, "created_at": now.isoformat()}]
    data = build_profile_data(events, {"1": _paper(["cs.CL"])}, now=now)
    assert data["top_categories"] == {}
    assert data["total_interactions"] == 1


def test_build_profile_data_zero_value_has_zero_weight():
    now = datetime.now(timezone.utc)
    events = [{"arxiv_id": "1", "event_type": "like", "value": 0, "created_at": now.isoformat()}]
    data = build_profile_data(events, {"1": _paper(["cs.CL"])}, now=now)
    assert data["top_categories"] == {}
    assert data["top_keywords"] == []
    assert data["preferred_years"] == []


def test_build_profile_data_ignores_non_numeric_value():
    now = datetime.now(timezone.utc)
    events = [
        {"arxiv_id": "1", "event_type": "like", "value": "bad", "created_at": now.isoformat()},
        {"arxiv_id": "1", "event_type": "like", "value": 1.0, "created_at": now.isoformat()},
    ]
    data = build_profile_data(events, {"1": _paper(["cs.CL"])}, now=now)
    assert list(data["top_categories"].keys()) == ["cs.CL"]
    assert abs(data["top_categories"]["cs.CL"] - 1.0) < 1e-6
    assert data["total_interactions"] == 2


def test_build_profile_data_empty_and_missing_papers():
    data = build_profile_data([], {})
    assert data["top_categories"] == {}
    assert data["quality_threshold"] == 5.0
    assert data["total_interactions"] == 0
    events = [{"arxiv_id": "missing", "event_type": "like", "value": 1.0, "created_at": datetime.now(timezone.utc).isoformat()}]
    data2 = build_profile_data(events, {})
    assert data2["top_keywords"] == []
