"""AC7：同一评委对同一项目只保留一条有效分，历史留痕；封榜前互不可见。"""
from tests.utils import BASE, assign, create_event, create_project, create_round, create_track, demo_check, judge_headers, set_dimensions, submit_score


def _setup(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    project_id = create_project(client, event_id, track_id, "星图助手")
    demo_check(client, project_id, "pass")
    round_id = create_round(client, event_id, track_id)
    set_dimensions(client, round_id, [("overall", "整体", 10000)])
    assign(client, round_id, project_id, "judge-1")
    assign(client, round_id, project_id, "judge-2")
    return round_id, project_id


def test_resubmission_keeps_one_valid_score(client):
    round_id, project_id = _setup(client)
    first = submit_score(client, round_id, "judge-1", project_id, 80)
    assert first.status_code == 201
    second = submit_score(client, round_id, "judge-1", project_id, 85)
    assert second.status_code == 201
    body = second.json()
    assert body["version_no"] == 2
    assert body["valid"] is True

    rows = client.get(f"{BASE}/rounds/{round_id}/scores", params={"judge_id": "judge-1"}).json()
    assert len(rows) == 2
    valid = [r for r in rows if r["valid"]]
    assert len(valid) == 1
    assert valid[0]["raw_total"] == 85.0
    old = next(r for r in rows if not r["valid"])
    assert old["superseded_by_id"] == valid[0]["id"]


def test_other_judge_scores_hidden_before_seal(client):
    round_id, project_id = _setup(client)
    submit_score(client, round_id, "judge-1", project_id, 80)
    hidden = client.get(
        f"{BASE}/rounds/{round_id}/scores", params={"judge_id": "judge-1"}, headers=judge_headers("judge-2")
    )
    assert hidden.status_code == 403
    assert hidden.json()["detail"]["code"] == "scores_hidden_before_seal"


def test_sealed_round_is_read_only(client):
    round_id, project_id = _setup(client)
    submit_score(client, round_id, "judge-1", project_id, 80)
    seal = client.post(f"{BASE}/rounds/{round_id}/seal", json={"sealed_by": "赛事负责人"})
    assert seal.status_code == 200
    visible = client.get(
        f"{BASE}/rounds/{round_id}/scores", params={"judge_id": "judge-1"}, headers=judge_headers("judge-2")
    )
    assert visible.status_code == 200
    assert len(visible.json()) == 1
    blocked = submit_score(client, round_id, "judge-1", project_id, 95)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "round_sealed"
