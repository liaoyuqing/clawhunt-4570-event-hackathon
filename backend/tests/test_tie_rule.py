"""AC8：同分自动待裁定，登记规则后按规则排序，裁定结果可回写顺序。"""
from tests.utils import BASE, assign, create_event, create_project, create_round, create_track, demo_check, set_dimensions, submit_score


def _world(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    a = create_project(client, event_id, track_id, "星图助手")
    b = create_project(client, event_id, track_id, "光年笔记")
    demo_check(client, a, "pass")
    demo_check(client, b, "pass")
    round_id = create_round(client, event_id, track_id, name="终选评审", kind="final", seq=1)
    set_dimensions(client, round_id, [("overall", "整体", 10000)])
    for project_id in (a, b):
        assign(client, round_id, project_id, "judge-1")
    assert submit_score(client, round_id, "judge-1", a, 90).status_code == 201
    assert submit_score(client, round_id, "judge-1", b, 87).status_code == 201
    assert client.patch(
        f"{BASE}/rounds/{round_id}", json={"market_bonus_enabled": True, "bonus_map": {"1": 0, "2": 3}}
    ).status_code == 200
    for voter in ("v1", "v2"):
        client.post(f"{BASE}/rounds/{round_id}/market-votes", json={"project_id": a, "voter_key": voter})
    client.post(f"{BASE}/rounds/{round_id}/market-votes", json={"project_id": b, "voter_key": "v3"})
    return event_id, a, b, round_id


def test_tie_creates_pending_adjudication_once(client):
    _, a, b, round_id = _world(client)
    first = client.get(f"{BASE}/rounds/{round_id}/leaderboard").json()
    assert first["tie_pending"] is True
    assert first["rule"] is None
    assert len(first["adjudications"]) == 1
    rows = {r["project_id"]: r for r in first["rows"]}
    assert rows[a]["total"] == 90.0
    assert rows[b]["total"] == 90.0
    assert rows[a]["rank"] == 1 and rows[b]["rank"] == 1

    second = client.get(f"{BASE}/rounds/{round_id}/leaderboard").json()
    assert len(second["adjudications"]) == 1
    assert second["adjudications"][0]["id"] == first["adjudications"][0]["id"]


def test_tie_rule_makes_order_deterministic(client):
    event_id, a, b, round_id = _world(client)
    created = client.post(
        f"{BASE}/tie-rules",
        json={
            "event_id": event_id,
            "round_id": round_id,
            "name": "终选同分规则",
            "description": "总分相同先看评委原始分，再看市集票数，最后按项目名",
            "rule_type": "raw_score_desc",
            "rule_version": "2026.12-r1",
            "registered_by": "赛事负责人",
        },
    )
    assert created.status_code == 201, created.text
    board = client.get(f"{BASE}/rounds/{round_id}/leaderboard").json()
    assert board["rule"]["rule_type"] == "raw_score_desc"
    assert board["tie_pending"] is False
    assert [r["project_id"] for r in board["rows"][:2]] == [a, b]


def test_adjudication_resolution_reorders_group(client):
    _, a, b, round_id = _world(client)
    board = client.get(f"{BASE}/rounds/{round_id}/leaderboard").json()
    adjudication_id = board["adjudications"][0]["id"]
    resolved = client.post(
        f"{BASE}/adjudications/{adjudication_id}/resolve",
        json={
            "decided_by": "赛事负责人 老陈",
            "decision": "B 队现场演示更完整，同分时列前",
            "note": "双方原始分与票数相同按规程第 5 条裁定",
            "ordered_project_ids": [b, a],
        },
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"
    after = client.get(f"{BASE}/rounds/{round_id}/leaderboard").json()
    assert [r["project_id"] for r in after["rows"][:2]] == [b, a]
