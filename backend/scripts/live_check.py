"""验收自检：对着已启动的服务跑一遍关键判据，逐行打印实测值。

用法：
    python scripts/live_check.py
    API_BASE=http://<部署主机>:8080/api/v1 python scripts/live_check.py
脚本只新建自己的一组活动/赛道/队伍/轮次，不改动演示数据；任一判据不符则退出码 1。
"""
from __future__ import annotations

import os
import sys

import httpx

BASE = os.environ.get("API_BASE", "").rstrip("/")
if not BASE:
    raise SystemExit("请设置 API_BASE，例如 API_BASE=http://<部署主机>:8080/api/v1")
ADMIN = {"X-Actor-Id": "live-check", "X-Role": "admin"}
failures: list[str] = []


def check(name: str, ok: bool, detail: str) -> None:
    print(f"CHECK {name} {'PASS' if ok else 'FAIL'} {detail}")
    if not ok:
        failures.append(name)


def main() -> int:
    client = httpx.Client(base_url=BASE, headers=ADMIN, timeout=30)
    suffix = os.urandom(2).hex()
    event = client.post("/events", json={"name": f"验收自检 {suffix}", "code": f"AC-{suffix}"}).json()
    track = client.post("/tracks", json={"event_id": event["id"], "name": "AI 应用赛道", "code": "AI"}).json()
    team = client.post("/teams", json={"event_id": event["id"], "name": "自检队", "members": [{"name": "自检员"}]}).json()
    project = client.post(
        "/projects",
        json={"event_id": event["id"], "track_id": track["id"], "team_id": team["id"], "name": "自检项目"},
    ).json()
    detail = client.post(
        "/projects",
        json={"event_id": event["id"], "track_id": track["id"], "team_id": team["id"], "name": "自检项目二"},
    ).json()
    scoring_round = client.post(
        "/rounds", json={"event_id": event["id"], "track_id": track["id"], "name": "自检轮", "kind": "final", "seq": 1}
    ).json()
    ok = client.put(
        f"/rounds/{scoring_round['id']}/dimensions",
        json={"dimensions": [{"code": "overall", "name": "整体", "weight_bp": 10000}]},
    ).status_code == 200
    check("dimensions_10000", ok, "PUT /rounds/{id}/dimensions weight_bp=10000 -> 200")

    # 1) 未验证 Demo 不能进评审
    gate = client.post(
        f"/rounds/{scoring_round['id']}/scores",
        headers={"X-Actor-Id": "judge-1", "X-Role": "judge"},
        json={"judge_id": "judge-1", "project_id": project["id"], "dimension_scores": {"overall": 80}},
    )
    body = gate.json().get("detail", {})
    check(
        "demo_gate",
        gate.status_code == 409 and body.get("code") == "demo_not_verified",
        f"status={gate.status_code} code={body.get('code')} project_stage={body.get('project_stage')} verified={body.get('verified')}",
    )

    # 2) 退回必须写原因；补交后可评分
    missing_note = client.post(f"/projects/{project['id']}/demo-checks", json={"result": "fail", "checked_by": "自检员"})
    check(
        "fail_note_required",
        missing_note.status_code == 422 and missing_note.json()["detail"]["code"] == "note_required_for_fail",
        f"status={missing_note.status_code} code={missing_note.json().get('detail', {}).get('code')}",
    )
    failed = client.post(
        f"/projects/{project['id']}/demo-checks",
        json={"result": "fail", "checked_by": "自检员", "note": "链接打不开"},
    ).json()
    passed = client.post(
        f"/projects/{project['id']}/demo-checks",
        json={"result": "pass", "checked_by": "自检员", "note": "补交后可打开"},
    ).json()
    check(
        "resubmit_chain",
        failed["stage"] == "demo_returned" and passed["stage"] == "demo_verified" and passed["resubmit_of_id"] == failed["id"],
        f"fail_stage={failed['stage']} pass_stage={passed['stage']} resubmit_of_id_matches={passed['resubmit_of_id'] == failed['id']} due_at={failed.get('resubmit_due_at')}",
    )

    # 3) 权重不等于 10000 时拒绝
    bad = client.put(
        f"/rounds/{scoring_round['id']}/dimensions",
        json={"dimensions": [
            {"code": "a", "name": "A", "weight_bp": 6000},
            {"code": "b", "name": "B", "weight_bp": 5000},
        ]},
    )
    bad_detail = bad.json().get("detail", {})
    check(
        "weight_sum_guard",
        bad.status_code == 422 and bad_detail.get("code") == "weight_sum_invalid",
        f"status={bad.status_code} code={bad_detail.get('code')} weight_sum={bad_detail.get('weight_sum')} message={bad_detail.get('message')}",
    )

    # 4) 未分配评委不能打分
    not_assigned = client.post(
        f"/rounds/{scoring_round['id']}/scores",
        headers={"X-Actor-Id": "judge-9", "X-Role": "judge"},
        json={"judge_id": "judge-9", "project_id": project["id"], "dimension_scores": {"overall": 80}},
    )
    check(
        "assignment_required",
        not_assigned.status_code == 403 and not_assigned.json()["detail"]["code"] == "not_assigned",
        f"status={not_assigned.status_code} code={not_assigned.json().get('detail', {}).get('code')}",
    )

    # 5) 唯一有效分 + 历史留痕
    client.put(
        f"/rounds/{scoring_round['id']}/dimensions",
        json={"dimensions": [{"code": "overall", "name": "整体", "weight_bp": 10000}]},
    )
    assigned = client.put(
        f"/rounds/{scoring_round['id']}/assignments",
        json={
            "assignments": [
                {"project_id": project["id"], "judge_id": judge, "judge_name": judge}
                for judge in ("judge-1", "judge-2")
            ]
        },
    )
    check("assign_two_judges", assigned.status_code == 200, f"status={assigned.status_code} body={assigned.text[:160]}")
    r1 = client.post(
        f"/rounds/{scoring_round['id']}/scores",
        headers={"X-Actor-Id": "judge-1", "X-Role": "judge"},
        json={"judge_id": "judge-1", "project_id": project["id"], "dimension_scores": {"overall": 86}},
    )
    r2 = client.post(
        f"/rounds/{scoring_round['id']}/scores",
        headers={"X-Actor-Id": "judge-1", "X-Role": "judge"},
        json={"judge_id": "judge-1", "project_id": project["id"], "dimension_scores": {"overall": 88}},
    )
    check("scores_accepted", r1.status_code == 201 and r2.status_code == 201, f"first={r1.status_code} second={r2.status_code} second_body={r2.text[:200]}")
    first = r1.json() if r1.status_code == 201 else {"version_no": "?"}
    second = r2.json() if r2.status_code == 201 else {"version_no": "?"}
    rows = client.get(f"/rounds/{scoring_round['id']}/scores", params={"judge_id": "judge-1"}).json()
    valid = [row for row in rows if row["valid"]]
    old = [row for row in rows if not row["valid"]]
    check(
        "one_valid_score",
        len(valid) == 1 and len(old) == 1 and old[0]["superseded_by_id"] == valid[0]["id"],
        f"requests=2 rows={len(rows)} valid={len(valid)} v1={first['version_no']} v2={second['version_no']} old_superseded={old[0]['superseded_by_id'] == valid[0]['id']}",
    )

    # 6) 市集投票与名次（封榜前先投）
    client.patch(
        f"/rounds/{scoring_round['id']}",
        json={"market_bonus_enabled": True, "bonus_map": {"1": 5, "2": 3, "3": 2}},
    )
    client.post(
        f"/rounds/{scoring_round['id']}/scores",
        headers={"X-Actor-Id": "judge-2", "X-Role": "judge"},
        json={"judge_id": "judge-2", "project_id": project["id"], "dimension_scores": {"overall": 84}},
    )
    market = client.post(
        f"/rounds/{scoring_round['id']}/market-votes", json={"project_id": detail["id"], "voter_key": f"v-{suffix}"}
    )
    results = client.get(f"/rounds/{scoring_round['id']}/market-results").json()
    top = results["results"][0]
    check(
        "market_rank",
        market.status_code == 201 and top["rank"] == 1 and top["bonus"] > 0,
        f"vote_status={market.status_code} top={top['project_name']} rank={top['rank']} votes={top['votes']} bonus={top['bonus']} bonus_enabled={results['bonus_enabled']}",
    )
    board = client.get(f"/rounds/{scoring_round['id']}/leaderboard").json()
    print(
        "BOARD "
        + " | ".join(
            f"{row['project_name']}:total={row['total']} raw={row['raw_score']} bonus={row['bonus']} market_rank={row['market_rank']}"
            for row in board["rows"]
        )
    )
    print(f"BOARD tie_pending={board['tie_pending']} adjudications={len(board.get('adjudications', []))}")

    # 7) 封榜前互不可见，封榜后可读且禁写
    hidden = client.get(
        f"/rounds/{scoring_round['id']}/scores",
        params={"judge_id": "judge-1"},
        headers={"X-Actor-Id": "judge-2", "X-Role": "judge"},
    )
    sealed = client.post(f"/rounds/{scoring_round['id']}/seal", json={"sealed_by": "自检员"})
    visible = client.get(
        f"/rounds/{scoring_round['id']}/scores",
        params={"judge_id": "judge-1"},
        headers={"X-Actor-Id": "judge-2", "X-Role": "judge"},
    )
    blocked = client.post(
        f"/rounds/{scoring_round['id']}/scores",
        headers={"X-Actor-Id": "judge-1", "X-Role": "judge"},
        json={"judge_id": "judge-1", "project_id": project["id"], "dimension_scores": {"overall": 90}},
    )
    check(
        "seal_behaviour",
        hidden.status_code == 403 and sealed.status_code == 200 and visible.status_code == 200 and blocked.status_code == 409,
        f"before_seal={hidden.status_code}/{hidden.json().get('detail', {}).get('code')} seal={sealed.status_code} after_seal={visible.status_code} write_after_seal={blocked.status_code}/{blocked.json().get('detail', {}).get('code')}",
    )
    client.close()
    print(f"RESULT {'OK' if not failures else 'FAILED: ' + ','.join(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())