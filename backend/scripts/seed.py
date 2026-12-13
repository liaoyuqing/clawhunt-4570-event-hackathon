"""演示数据：一次写入活动、队伍、项目、Demo 验证、成绩快照、两轮评审与市集投票。

用法（在 backend 目录、已配置 DATABASE_URL 与 DB_SCHEMA）：
    python scripts/seed.py
脚本会先清空本 schema 的业务表，可重复执行。
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app import models as m  # noqa: E402
from app import services as svc  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402

NOW = datetime(2026, 12, 13, 2, 0, tzinfo=timezone.utc)


def truncate() -> None:
    tables = ", ".join(f'{m.SCHEMA}."{t.name}"' for t in reversed(m.Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def main() -> None:
    truncate()
    db = SessionLocal()
    try:
        event = m.Event(
            name="2026 城市黑客松 · 决赛日",
            code="EVT-HACK-2026",
            event_type="hackathon",
            timezone="Asia/Shanghai",
            hackathon_enabled=True,
            start_at=NOW - timedelta(days=2),
            end_at=NOW + timedelta(days=1),
            created_by="赛事运营 小周",
        )
        db.add(event)
        db.flush()

        ai = m.Track(event_id=event.id, name="AI 应用赛道", code="AI", sort_order=0, created_by="赛事运营 小周")
        hw = m.Track(event_id=event.id, name="硬件创新赛道", code="HW", sort_order=1, created_by="赛事运营 小周")
        db.add_all([ai, hw])
        db.flush()

        def team(name: str, members: list[str], track_event: uuid.UUID = event.id) -> m.Team:
            row = m.Team(event_id=track_event, name=name, created_by="赛事运营 小周")
            db.add(row)
            db.flush()
            for member in members:
                db.add(m.TeamMember(team_id=row.id, name=member, created_by="赛事运营 小周"))
            return row

        beidou = team("北斗队", ["李雷", "韩梅梅"])
        guangnian = team("光年队", ["顾清", "周远"])
        chaoxi = team("潮汐队", ["陈星", "林可"])
        shiguang = team("拾光队", ["王雨"])
        nanshan = team("南山队", ["李 雷"])  # 与北斗队「李雷」规范化同名，触发人工核对
        lingxi = team("灵犀队", ["赵一", "钱二"])

        def project(team_row: m.Team, track: m.Track, name: str, summary: str, stage: str, demo_url: str) -> m.Project:
            row = m.Project(
                event_id=event.id, track_id=track.id, team_id=team_row.id, name=name, summary=summary,
                demo_url=demo_url, stage=stage, created_by="赛事运营 小周",
            )
            db.add(row)
            db.flush()
            return row

        xingtu = project(beidou, ai, "星图助手", "把比赛现场照片自动整理成可检索的图文战报", "demo_verified", "https://demo.example.com/xingtu")
        guangnian_note = project(guangnian, ai, "光年笔记", "面向长会议的语音纪要，自动抽取结论与待办", "demo_verified", "https://demo.example.com/guangnian")
        chaoxi_cal = project(chaoxi, ai, "潮汐日历", "按精力曲线自动排程的团队日历", "demo_verified", "https://demo.example.com/chaoxi")
        shiguang_map = project(shiguang, ai, "拾光地图", "把城市漫步路线生成可分享的故事地图", "demo_pending", "https://demo.example.com/shiguang")
        lingxi_box = project(lingxi, hw, "灵犀盒子", "离线语音控制的桌面小硬件", "demo_verified", "https://demo.example.com/lingxi")

        # 星图/光年/潮汐通过验证；潮汐有一次退回补交记录
        db.add_all([
            m.DemoCheck(project_id=xingtu.id, checked_at=NOW - timedelta(hours=20), result="pass",
                        checked_by="赛事负责人 老陈", note="现场演示顺畅，扫码可打开", created_by="赛事负责人 老陈"),
            m.DemoCheck(project_id=guangnian_note.id, checked_at=NOW - timedelta(hours=19), result="pass",
                        checked_by="赛事负责人 老陈", note="麦克风与纪要链路正常", created_by="赛事负责人 老陈"),
            m.DemoCheck(project_id=chaoxi_cal.id, checked_at=NOW - timedelta(hours=18), result="fail",
                        checked_by="赛事负责人 老陈", note="演示链接 502，现场打不开", resubmit_due_at=NOW + timedelta(days=1),
                        created_by="赛事负责人 老陈"),
            m.DemoCheck(project_id=lingxi_box.id, checked_at=NOW - timedelta(hours=6), result="pass",
                        checked_by="赛事负责人 老陈", note="硬件现场开机可用", created_by="赛事负责人 老陈"),
        ])
        db.flush()
        failed = db.query(m.DemoCheck).filter(m.DemoCheck.project_id == chaoxi_cal.id).one()
        db.add(m.DemoCheck(project_id=chaoxi_cal.id, checked_at=NOW - timedelta(hours=15), result="pass",
                           checked_by="赛事负责人 老陈", note="补交新链接后可打开", resubmit_of_id=failed.id,
                           created_by="赛事负责人 老陈"))
        db.flush()

        # 成绩快照 v1（线下评委签字确认的分数表）
        scores_csv = (
            "项目名称,赛道,得分\n"
            "星图助手,AI 应用赛道,88\n"
            "光年笔记,AI 应用赛道,85\n"
            "潮汐日历,AI 应用赛道,81\n"
        ).encode("utf-8")
        snapshot, _, _ = svc.create_snapshot(
            db, event_id=event.id, track_id=ai.id, file_name="现场评分-第一轮.csv", content=scores_csv,
            rule_version="2026.12-v1", confirmed_by="赛事运营 小周", published_at=NOW - timedelta(hours=12),
            actor="赛事运营 小周", note="现场评委签字确认版", award_slots=1, finalist_cutoff=3,
        )

        base = m.ScoringRound(event_id=event.id, track_id=ai.id, name="基础评审", kind="base", seq=1,
                              finalist_cutoff=2, award_slots=1, created_by="赛事运营 小周")
        final = m.ScoringRound(event_id=event.id, track_id=ai.id, name="终选评审", kind="final", seq=2,
                               finalist_cutoff=2, award_slots=1, market_bonus_enabled=True,
                               bonus_map={"1": 5, "2": 3, "3": 2}, created_by="赛事运营 小周")
        db.add_all([base, final])
        db.flush()

        for scoring_round in (base, final):
            db.add_all([
                m.ScoringDimension(round_id=scoring_round.id, code="innovation", name="创新与完成度", weight_bp=6000, created_by="赛事运营 小周"),
                m.ScoringDimension(round_id=scoring_round.id, code="execution", name="现场演示", weight_bp=4000, created_by="赛事运营 小周"),
            ])

        judges = [("judge-1", "评委 王老师"), ("judge-2", "评委 李工"), ("judge-3", "评委 张总")]
        for scoring_round in (base, final):
            for proj in (xingtu, guangnian_note, chaoxi_cal):
                for judge_id, judge_name in judges:
                    db.add(m.Assignment(round_id=scoring_round.id, project_id=proj.id, judge_id=judge_id,
                                        judge_name=judge_name, created_by="赛事运营 小周"))
        db.flush()

        base_scores = {xingtu.id: [92, 88, 84], guangnian_note.id: [88, 84, 83], chaoxi_cal.id: [85, 80, 78]}
        final_scores = {xingtu.id: [88, 86, 84], guangnian_note.id: [86, 84, 82], chaoxi_cal.id: [82, 80, 78]}
        for scoring_round, table in ((base, base_scores), (final, final_scores)):
            for project_id, values in table.items():
                for (judge_id, _), value in zip(judges, values):
                    innovation = value + 2 if value < 98 else value
                    execution = value - 2
                    raw = round(innovation * 0.6 + execution * 0.4, 2)
                    db.add(m.JudgeScore(
                        round_id=scoring_round.id, project_id=project_id, judge_id=judge_id, version_no=1,
                        valid=True, dimension_scores={"innovation": innovation, "execution": execution},
                        raw_total=raw, submitted_at=NOW - timedelta(hours=8), created_by=judge_id,
                        comment="现场答辩完整，演示可复现" if value >= 84 else "演示略紧，功能可运行",
                    ))
        db.flush()

        # 市集投票：光年 7 票、星图 5 票、潮汐 2 票
        voters = [f"观众-{i:03d}" for i in range(1, 15)]
        for voter in voters[:7]:
            db.add(m.MarketVote(round_id=final.id, project_id=guangnian_note.id, voter_key=voter, created_by="现场观众"))
        for voter in voters[7:12]:
            db.add(m.MarketVote(round_id=final.id, project_id=xingtu.id, voter_key=voter, created_by="现场观众"))
        for voter in voters[12:14]:
            db.add(m.MarketVote(round_id=final.id, project_id=chaoxi_cal.id, voter_key=voter, created_by="现场观众"))

        db.commit()
        print(f"SEED OK event={event.id} track={ai.id} snapshot=v{snapshot.version_no} base={base.id} final={final.id}")
        print(f"projects: {xingtu.name}, {guangnian_note.name}, {chaoxi_cal.name}, {shiguang_map.name}, {lingxi_box.name}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
