"""AC3：成绩修正生成新版本，旧版可查、可追溯受影响项目。"""
from tests.utils import BASE, create_event, create_project, create_track, demo_check

V1 = """项目名称,赛道,得分
星图助手,AI 应用赛道,90
光年笔记,AI 应用赛道,85
潮汐日历,AI 应用赛道,80
"""
V2 = """项目名称,赛道,得分
星图助手,AI 应用赛道,90
光年笔记,AI 应用赛道,85
潮汐日历,AI 应用赛道,95
"""


def _setup(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    ids = {}
    for name in ("星图助手", "光年笔记", "潮汐日历"):
        ids[name] = create_project(client, event_id, track_id, name)
        demo_check(client, ids[name], result="pass")
    return event_id, track_id, ids


def _commit(client, event_id, track_id, content, version="2026.12-v1"):
    return client.post(
        f"{BASE}/score-imports/commit",
        data={
            "event_id": event_id,
            "track_id": track_id,
            "rule_version": version,
            "confirmed_by": "赛事运营 小周",
            "award_slots": "1",
            "finalist_cutoff": "2",
        },
        files={"file": (f"成绩-{version}.csv", content.encode("utf-8"), "text/csv")},
    )


def test_revise_creates_new_version_and_marks_old_superseded(client):
    event_id, track_id, ids = _setup(client)
    first = _commit(client, event_id, track_id, V1)
    assert first.status_code == 201, first.text
    v1 = first.json()
    assert v1["version_no"] == 1
    assert [r["status"] for r in v1["rows"]].count("matched") == 3

    revised = client.post(
        f"{BASE}/score-snapshots/{v1['id']}/revise",
        data={"rule_version": "2026.12-v2", "confirmed_by": "赛事负责人 老陈", "note": "潮汐日历现场加分复核"},
        files={"file": ("成绩-修正.csv", V2.encode("utf-8"), "text/csv")},
    )
    assert revised.status_code == 201, revised.text
    v2 = revised.json()
    assert v2["version_no"] == 2
    assert v2["supersedes_id"] == v1["id"]
    assert v2["rule_version"] == "2026.12-v2"

    old = client.get(f"{BASE}/score-snapshots/{v1['id']}").json()
    assert old["status"] == "superseded"
    assert old["version_no"] == 1
    assert len(old["rows"]) == 3

    affected = {row["project_id"]: row for row in v2["affected"]}
    assert ids["潮汐日历"] in affected
    assert affected[ids["潮汐日历"]]["old_rank"] == 3
    assert affected[ids["潮汐日历"]]["new_rank"] == 1
    assert affected[ids["潮汐日历"]]["new_award"] is True
    assert affected[ids["星图助手"]]["old_award"] is True
    assert affected[ids["星图助手"]]["new_award"] is False
    assert affected[ids["光年笔记"]]["new_qualified"] is False

    listing = client.get(f"{BASE}/score-snapshots", params={"event_id": event_id, "track_id": track_id}).json()
    assert [s["version_no"] for s in listing] == [1, 2]
    assert [s["status"] for s in listing] == ["superseded", "published"]


def test_published_snapshot_requires_metadata(client):
    event_id, track_id, _ = _setup(client)
    missing = client.post(
        f"{BASE}/score-imports/commit",
        data={"event_id": event_id, "track_id": track_id, "confirmed_by": "小周"},
        files={"file": ("成绩.csv", V1.encode("utf-8"), "text/csv")},
    )
    assert missing.status_code == 422
