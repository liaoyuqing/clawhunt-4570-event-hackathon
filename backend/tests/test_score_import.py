"""AC1：成绩文件导入可追溯到来源文件、规则版本、确认人与各项目 Demo 验证结果。"""
import hashlib

from tests.utils import BASE, create_event, create_project, create_track, demo_check

CSV = """项目名称,赛道,得分
星图助手,AI 应用赛道,88.5
光年笔记,AI 应用赛道,abc
星图助手,硬件赛道,90
幽灵项目,AI 应用赛道,70
"""


def _setup(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    p1 = create_project(client, event_id, track_id, "星图助手")
    p2 = create_project(client, event_id, track_id, "光年笔记")
    demo_check(client, p1, result="pass")
    demo_check(client, p2, result="pass")
    return event_id, track_id


def _upload(url, client, event_id, track_id, content=CSV, filename="确认成绩.csv", **extra):
    data = {"event_id": event_id, "track_id": track_id, **extra}
    return client.post(url, data=data, files={"file": (filename, content.encode("utf-8"), "text/csv")})


def test_preview_reports_matched_mismatched_unknown(client):
    event_id, track_id = _setup(client)
    response = _upload(f"{BASE}/score-imports/preview", client, event_id, track_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["match_count"], body["mismatch_count"], body["unknown_count"]) == (1, 2, 1)
    issues = {row["row_no"]: row["issue"] for row in body["rows"] if row["status"] != "matched"}
    assert "不是数字" in issues[3]
    assert "赛道不一致" in issues[4]
    assert "同名项目" in issues[5] or "没有同名项目" in issues[5]


def test_commit_keeps_traceable_fields_and_demo_result(client):
    event_id, track_id = _setup(client)
    response = _upload(
        f"{BASE}/score-imports/commit",
        client,
        event_id,
        track_id,
        rule_version="2026.12-v1",
        confirmed_by="赛事运营 小周",
        published_at="2026-12-12T02:30:00+00:00",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version_no"] == 1
    assert body["source_file_name"] == "确认成绩.csv"
    assert body["file_sha256"] == hashlib.sha256(CSV.encode("utf-8")).hexdigest()
    assert body["rule_version"] == "2026.12-v1"
    assert body["confirmed_by"] == "赛事运营 小周"
    assert body["published_at"].startswith("2026-12-12T02:30:00")
    matched = [row for row in body["rows"] if row["status"] == "matched"]
    assert len(matched) == 1
    assert matched[0]["demo_verified"] is True
    assert matched[0]["demo"]["checked_by"] == "赛事负责人"
    # 旧版本仍可按 id 查看
    detail = client.get(f"{BASE}/score-snapshots/{body['id']}").json()
    assert detail["file_sha256"] == body["file_sha256"]
    assert len(detail["mismatched"]) == 3


def test_same_file_cannot_be_imported_twice(client):
    event_id, track_id = _setup(client)
    first = _upload(f"{BASE}/score-imports/commit", client, event_id, track_id, rule_version="v1", confirmed_by="小周")
    assert first.status_code == 201
    again = _upload(f"{BASE}/score-imports/commit", client, event_id, track_id, rule_version="v1", confirmed_by="小周")
    assert again.status_code == 409
    assert "已导入过" in again.json()["detail"]["message"]


def test_missing_column_rejected_with_list(client):
    event_id, track_id = _setup(client)
    response = _upload(
        f"{BASE}/score-imports/preview", client, event_id, track_id, content="项目名称,得分\n星图助手,88\n"
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["missing"] == ["赛道"]
