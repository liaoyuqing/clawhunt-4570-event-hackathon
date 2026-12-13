"""AC6：维度权重合计必须 100%，缺评委不能给总分，未分配不能打分。"""
from tests.utils import BASE, assign, create_event, create_project, create_round, create_track, demo_check, set_dimensions, submit_score


def _round_with_projects(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    p1 = create_project(client, event_id, track_id, "星图助手")
    p2 = create_project(client, event_id, track_id, "光年笔记")
    demo_check(client, p1, "pass")
    demo_check(client, p2, "pass")
    round_id = create_round(client, event_id, track_id)
    return event_id, track_id, round_id, p1, p2


def test_weight_sum_must_be_10000(client):
    _, _, round_id, _, _ = _round_with_projects(client)
    bad = set_dimensions(client, round_id, [("innovation", "创新", 6000), ("execution", "完成度", 5000)])
    assert bad.status_code == 422
    detail = bad.json()["detail"]
    assert detail["code"] == "weight_sum_invalid"
    assert detail["weight_sum"] == 11000
    assert "110.00%" in detail["message"]

    ok = set_dimensions(client, round_id, [("innovation", "创新", 5000), ("execution", "完成度", 5000)])
    assert ok.status_code == 200
    assert ok.json()["weight_sum"] == 10000


def test_unassigned_judge_cannot_score(client):
    _, _, round_id, p1, _ = _round_with_projects(client)
    set_dimensions(client, round_id, [("innovation", "创新", 5000), ("execution", "完成度", 5000)])
    response = submit_score(client, round_id, "judge-x", p1, 80)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "not_assigned"


def test_missing_judge_keeps_total_empty(client):
    _, _, round_id, p1, _ = _round_with_projects(client)
    set_dimensions(client, round_id, [("overall", "整体", 10000)])
    assign(client, round_id, p1, "judge-1")
    assign(client, round_id, p1, "judge-2")
    assert submit_score(client, round_id, "judge-1", p1, 90).status_code == 201

    leaderboard = client.get(f"{BASE}/rounds/{round_id}/leaderboard").json()
    row = next(r for r in leaderboard["rows"] if r["project_id"] == p1)
    assert row["state"] == "incomplete"
    assert row["total"] is None
    assert leaderboard["rows"][0]["rank"] is None

    assert submit_score(client, round_id, "judge-2", p1, 80).status_code == 201
    leaderboard = client.get(f"{BASE}/rounds/{round_id}/leaderboard").json()
    row = next(r for r in leaderboard["rows"] if r["project_id"] == p1)
    assert row["state"] == "ready"
    assert row["raw_score"] == 85.0
    assert row["total"] == 85.0
    assert row["rank"] == 1


def test_dimension_weight_applied_to_score(client):
    _, _, round_id, p1, _ = _round_with_projects(client)
    set_dimensions(client, round_id, [("innovation", "创新", 6000), ("execution", "完成度", 4000)])
    assign(client, round_id, p1, "judge-1")
    response = client.post(
        f"{BASE}/rounds/{round_id}/scores",
        json={"project_id": p1, "judge_id": "judge-1", "dimension_scores": {"innovation": 90, "execution": 80}},
        headers={"X-Actor-Id": "judge-1", "X-Role": "judge"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["raw_total"] == 86.0
