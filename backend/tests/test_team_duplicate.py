"""AC4：同名或疑似跨队队员提示人工核对。"""
from tests.utils import BASE, create_event, create_person, create_team


def test_same_name_across_teams_warns(client):
    event_id = create_event(client)
    create_team(client, event_id, "北斗队", [{"name": "李雷"}, {"name": "韩梅梅"}])
    team2 = create_team(client, event_id, "南山队", [{"name": "李 雷"}])
    assert team2["warnings"], "跨队同名应给出提示"
    reasons = {r for s in team2["duplicate_suspects"] for r in s["reasons"]}
    assert "same_name" in reasons
    assert "北斗队" in team2["warnings"][0]


def test_same_person_id_across_teams_warns(client):
    event_id = create_event(client)
    person_id = create_person(event_id, "王五")
    create_team(client, event_id, "一号队", [{"name": "王五", "person_id": person_id}])
    team2 = create_team(client, event_id, "二号队", [{"name": "赵六", "person_id": person_id}])
    reasons = {r for s in team2["duplicate_suspects"] for r in s["reasons"]}
    assert "same_person" in reasons


def test_single_member_team_has_no_warning(client):
    event_id = create_event(client)
    team = create_team(client, event_id, "独行队", [{"name": "顾清"}])
    assert team["warnings"] == []


def test_empty_member_name_rejected(client):
    event_id = create_event(client)
    response = client.post(f"{BASE}/teams", json={"event_id": event_id, "name": "空队", "members": [{"name": "  "}]})
    assert response.status_code == 422


def test_confirm_duplicate_writes_record(client):
    event_id = create_event(client)
    create_team(client, event_id, "北斗队", [{"name": "李雷"}])
    team2 = create_team(client, event_id, "南山队", [{"name": "李雷"}])
    member_id = team2["members"][0]["id"]
    response = client.post(
        f"{BASE}/members/{member_id}/confirm-duplicate",
        json={"result": "no_conflict", "checked_by": "赛事运营 小周", "note": "同一人两支队都报名，已电话确认"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["result"] == "no_conflict"
    assert body["checked_by"] == "赛事运营 小周"
    detail = client.get(f"{BASE}/teams/{team2['id']}").json()
    assert detail["members"][0]["duplicate_confirmed"] is True
