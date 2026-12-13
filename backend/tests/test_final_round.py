"""AC5：基础轮取原始分，终选轮叠加市集加分，并且拆分可核对。"""
from tests.utils import BASE, assign, create_event, create_project, create_round, create_track, demo_check, set_dimensions, submit_score


def _world(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    a = create_project(client, event_id, track_id, "星图助手")
    b = create_project(client, event_id, track_id, "光年笔记")
    demo_check(client, a, "pass")
    demo_check(client, b, "pass")
    base = create_round(client, event_id, track_id, name="基础评审", kind="base", seq=1)
    final = create_round(client, event_id, track_id, name="终选评审", kind="final", seq=2)
    for round_id in (base, final):
        set_dimensions(client, round_id, [("overall", "整体", 10000)])
        assign(client, round_id, a, "judge-1")
        assign(client, round_id, b, "judge-1")
    return event_id, track_id, a, b, base, final


def test_base_round_uses_raw_score(client):
    _, _, a, _, base, _ = _world(client)
    assert submit_score(client, base, "judge-1", a, 86).status_code == 201
    board = client.get(f"{BASE}/rounds/{base}/leaderboard").json()
    row = next(r for r in board["rows"] if r["project_id"] == a)
    assert row["raw_score"] == 86.0
    assert row["bonus"] == 0.0
    assert row["total"] == 86.0


def test_final_round_adds_market_bonus(client):
    _, _, a, b, _, final = _world(client)
    assert submit_score(client, final, "judge-1", a, 86).status_code == 201
    assert submit_score(client, final, "judge-1", b, 70).status_code == 201
    for voter in ("v1", "v2", "v3"):
        assert client.post(f"{BASE}/rounds/{final}/market-votes", json={"project_id": b, "voter_key": voter}).status_code == 201
    assert client.post(f"{BASE}/rounds/{final}/market-votes", json={"project_id": a, "voter_key": "v4"}).status_code == 201

    patched = client.patch(
        f"{BASE}/rounds/{final}", json={"market_bonus_enabled": True, "bonus_map": {"1": 5, "2": 3}}
    )
    assert patched.status_code == 200, patched.text

    market = client.get(f"{BASE}/rounds/{final}/market-results").json()
    by_id = {r["project_id"]: r for r in market["results"]}
    assert by_id[b]["votes"] == 3 and by_id[b]["rank"] == 1
    assert by_id[a]["votes"] == 1 and by_id[a]["rank"] == 2
    assert by_id[b]["bonus"] == 5.0
    assert by_id[a]["bonus"] == 3.0

    board = client.get(f"{BASE}/rounds/{final}/leaderboard").json()
    row = next(r for r in board["rows"] if r["project_id"] == a)
    assert row["raw_score"] == 86.0
    assert row["bonus"] == 3.0
    assert row["total"] == 89.0
    assert row["market_rank"] == 2
    assert row["market_votes"] == 1
    other = next(r for r in board["rows"] if r["project_id"] == b)
    assert other["raw_score"] == 70.0
    assert other["bonus"] == 5.0
    assert other["total"] == 75.0
