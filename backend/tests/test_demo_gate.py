"""AC2：Demo 未验证通过不能进入评审；打不开可退回补交并留记录。"""
from datetime import datetime, timedelta, timezone

from tests.utils import assign, create_event, create_project, create_round, create_track, demo_check, judge_headers, set_dimensions, submit_score


def test_unverified_project_cannot_be_scored(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    project_id = create_project(client, event_id, track_id, "星图助手")
    round_id = create_round(client, event_id, track_id)
    assert set_dimensions(client, round_id, [("overall", "整体", 10000)]).status_code == 200
    response = submit_score(client, round_id, "judge-1", project_id, 80)
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "demo_not_verified"
    assert detail["project_stage"] == "demo_pending"
    assert detail["verified"] is False


def test_assignment_blocked_for_unverified_project(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    project_id = create_project(client, event_id, track_id, "光年笔记")
    round_id = create_round(client, event_id, track_id)
    response = assign(client, round_id, project_id, "judge-1")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "demo_not_verified"


def test_fail_then_resubmit_then_pass_chain(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    project_id = create_project(client, event_id, track_id, "潮汐日历")
    round_id = create_round(client, event_id, track_id)
    set_dimensions(client, round_id, [("overall", "整体", 10000)])

    due = datetime.now(timezone.utc) + timedelta(days=2)
    fail = demo_check(client, project_id, result="fail", note="现场演示链接 502", due=due)
    assert fail.status_code == 201, fail.text
    fail_body = fail.json()
    assert fail_body["stage"] == "demo_returned"
    assert fail_body["resubmit_due_at"] is not None

    blocked = submit_score(client, round_id, "judge-1", project_id, 90)
    assert blocked.status_code == 409

    passed = demo_check(client, project_id, result="pass", note="补交后现场可打开")
    assert passed.status_code == 201
    passed_body = passed.json()
    assert passed_body["stage"] == "demo_verified"
    assert passed_body["resubmit_of_id"] == fail_body["id"]

    history = client.get(f"/api/v1/projects/{project_id}/demo-checks").json()
    assert len(history["checks"]) == 2
    assert history["verified"] is True
    assert history["checks"][1]["resubmit_of_id"] == fail_body["id"]

    assert assign(client, round_id, project_id, "judge-1").status_code == 200
    scored = submit_score(client, round_id, "judge-1", project_id, 90)
    assert scored.status_code == 201, scored.text


def test_fail_requires_reason(client):
    event_id = create_event(client)
    track_id = create_track(client, event_id)
    project_id = create_project(client, event_id, track_id, "回声地图")
    response = demo_check(client, project_id, result="fail", note=" ")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "note_required_for_fail"
