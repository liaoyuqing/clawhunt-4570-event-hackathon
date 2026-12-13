"""测试辅助：通过公开接口造数据，避免直接操作 ORM。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

BASE = "/api/v1"


def create_person(event_id, name):
    """人员基础库属于 EVT-05，本系统只有只读桩；测试里直接落一条 person 供跨队同人校验使用。"""
    from uuid import UUID

    from app import models as m
    from app.db import SessionLocal

    with SessionLocal() as session:
        person = m.Person(event_id=UUID(str(event_id)), name=name, person_ref=f"ref-{name}", created_by="evt05")
        session.add(person)
        session.commit()
        session.refresh(person)
        return str(person.id)


def create_event(client, name="线下黑客松 2026", code="EVT-HACK-2026"):
    response = client.post(f"{BASE}/events", json={"name": name, "code": code})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_track(client, event_id, name="AI 应用赛道", code="AI", sort_order=0):
    response = client.post(f"{BASE}/tracks", json={"event_id": event_id, "name": name, "code": code, "sort_order": sort_order})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_team(client, event_id, name, members=None):
    payload = {"event_id": event_id, "name": name, "members": members or []}
    response = client.post(f"{BASE}/teams", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_project(client, event_id, track_id, name, team_id=None, demo_url="https://example.com/demo"):
    if team_id is None:
        team_id = create_team(client, event_id, f"{name} 队")["id"]
    response = client.post(
        f"{BASE}/projects",
        json={"event_id": event_id, "track_id": track_id, "team_id": team_id, "name": name, "demo_url": demo_url},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def demo_check(client, project_id, result="pass", note=None, checked_at=None, due=None):
    payload = {
        "checked_at": (checked_at or datetime.now(timezone.utc)).isoformat(),
        "result": result,
        "checked_by": "赛事负责人",
        "note": note,
    }
    if due:
        payload["resubmit_due_at"] = due.isoformat()
    response = client.post(f"{BASE}/projects/{project_id}/demo-checks", json=payload)
    return response


def create_round(client, event_id, track_id, name="基础评审", kind="base", seq=1, **kwargs):
    payload = {"event_id": event_id, "track_id": track_id, "name": name, "kind": kind, "seq": seq, **kwargs}
    response = client.post(f"{BASE}/rounds", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def set_dimensions(client, round_id, dimensions):
    payload = {"dimensions": [{"code": c, "name": n, "weight_bp": bp, "max_score": 100} for c, n, bp in dimensions]}
    return client.put(f"{BASE}/rounds/{round_id}/dimensions", json=payload)


def assign(client, round_id, project_id, judge_id, judge_name=None):
    payload = {"assignments": [{"project_id": project_id, "judge_id": judge_id, "judge_name": judge_name or judge_id}]}
    return client.put(f"{BASE}/rounds/{round_id}/assignments", json=payload)


def judge_headers(judge_id):
    return {"X-Actor-Id": judge_id, "X-Role": "judge", "X-Actor-Name": judge_id}


def submit_score(client, round_id, judge_id, project_id, score, dimensions=None):
    payload = {
        "project_id": project_id,
        "judge_id": judge_id,
        "dimension_scores": dimensions or {"overall": score},
    }
    return client.post(f"{BASE}/rounds/{round_id}/scores", json=payload, headers=judge_headers(judge_id))
