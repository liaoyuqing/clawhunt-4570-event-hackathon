"""赛事板块核心规则：Demo 闸门、同名核对、成绩版本、评分计算、市集加分、榜单与同分裁定。"""
from __future__ import annotations

import csv
import hashlib
import io
import statistics
import unicodedata
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Iterable

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m

REQUIRED_COLUMNS = ("项目名称", "赛道", "得分")
COLUMN_ALIASES = {
    "项目名称": ("项目名称", "项目", "project", "project_name", "name"),
    "赛道": ("赛道", "track", "track_name"),
    "得分": ("得分", "分数", "成绩", "score", "points"),
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def norm_name(value: str | None) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value)
    return "".join(text.split()).lower()


def as_float(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


# ---------------------------------------------------------------- Demo 闸门
def demo_checks(db: Session, project_id: uuid.UUID) -> list[m.DemoCheck]:
    return list(
        db.scalars(
            select(m.DemoCheck)
            .where(m.DemoCheck.project_id == project_id, m.DemoCheck.deleted_at.is_(None))
            .order_by(m.DemoCheck.checked_at.asc(), m.DemoCheck.created_at.asc())
        )
    )


def latest_demo_check(db: Session, project_id: uuid.UUID) -> m.DemoCheck | None:
    rows = demo_checks(db, project_id)
    return rows[-1] if rows else None


def demo_verified(db: Session, project: m.Project) -> dict:
    latest = latest_demo_check(db, project.id)
    verified = project.stage == "demo_verified" and latest is not None and latest.result == "pass"
    return {
        "verified": verified,
        "stage": project.stage,
        "checked_at": latest.checked_at.isoformat() if latest else None,
        "result": latest.result if latest else None,
        "checked_by": latest.checked_by if latest else None,
    }


def assert_demo_gate(db: Session, project: m.Project) -> None:
    """只有 Demo 验证通过的项目可以进入评审；未通过抛 DemoGateError（路由层转 409）。"""
    state = demo_verified(db, project)
    if not state["verified"]:
        raise DemoGateError(state)


class DemoGateError(Exception):
    def __init__(self, state: dict):
        self.state = state
        super().__init__("demo_not_verified")


# ------------------------------------------------------------ 同名 / 跨队核对
def member_suspects(db: Session, event_id: uuid.UUID, team_id: uuid.UUID | None = None) -> list[dict]:
    """返回全 event 范围内的同名与同一人员跨队嫌疑；team_id 给定时只算该队成员。"""
    teams = {t.id: t for t in db.scalars(select(m.Team).where(m.Team.event_id == event_id, m.Team.deleted_at.is_(None)))}
    members = list(
        db.scalars(
            select(m.TeamMember).where(
                m.TeamMember.team_id.in_(list(teams.keys())), m.TeamMember.deleted_at.is_(None)
            )
        )
    ) if teams else []
    if team_id is not None:
        own = [x for x in members if x.team_id == team_id]
        others = members
    else:
        own = members
        others = members
    suspects: list[dict] = []
    seen: set[tuple] = set()
    for me in own:
        for other in others:
            if other.id == me.id:
                continue
            if team_id is not None and other.team_id == team_id and other.name == me.name and other.id < me.id:
                continue
            reasons = []
            if norm_name(me.name) and norm_name(me.name) == norm_name(other.name):
                reasons.append("same_name")
            if me.person_id is not None and me.person_id == other.person_id:
                reasons.append("same_person")
            if not reasons:
                continue
            key = (str(me.id), str(other.id))
            if key in seen:
                continue
            seen.add(key)
            suspects.append(
                {
                    "member_id": str(me.id),
                    "member_name": me.name,
                    "team_id": str(me.team_id),
                    "team_name": teams[me.team_id].name if me.team_id in teams else "",
                    "other_member_id": str(other.id),
                    "other_member_name": other.name,
                    "other_team_id": str(other.team_id),
                    "other_team_name": teams[other.team_id].name if other.team_id in teams else "",
                    "reasons": reasons,
                }
            )
    return suspects


# ---------------------------------------------------------------- 成绩文件
class ScoreFileError(ValueError):
    def __init__(self, message: str, missing: list[str] | None = None):
        super().__init__(message)
        self.missing = missing or []


def _rows_from_xlsx(content: bytes) -> list[list]:
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    return [list(r) for r in ws.iter_rows(values_only=True)]


def _rows_from_csv(content: bytes) -> list[list]:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ScoreFileError("无法识别文件编码（支持 UTF-8 / GB18030）")
    return [row for row in csv.reader(io.StringIO(text))]


def parse_score_file(file_name: str, content: bytes) -> list[dict]:
    if not content:
        raise ScoreFileError("文件为空")
    lower = (file_name or "").lower()
    if lower.endswith(".xlsx"):
        raw_rows = _rows_from_xlsx(content)
    elif lower.endswith(".csv") or lower.endswith(".txt"):
        raw_rows = _rows_from_csv(content)
    else:
        raise ScoreFileError("只支持 .xlsx 或 .csv 成绩表")
    rows = [r for r in raw_rows if any(str(c).strip() for c in r if c is not None)]
    if not rows:
        raise ScoreFileError("文件里没有数据行")
    header = [str(c).strip() if c is not None else "" for c in rows[0]]
    index: dict[str, int] = {}
    missing = []
    for canonical in REQUIRED_COLUMNS:
        hit = None
        for i, col in enumerate(header):
            if col in COLUMN_ALIASES[canonical] or norm_name(col) in {norm_name(a) for a in COLUMN_ALIASES[canonical]}:
                hit = i
                break
        if hit is None:
            missing.append(canonical)
        else:
            index[canonical] = hit
    if missing:
        raise ScoreFileError("表头缺列：" + "、".join(missing), missing=missing)
    parsed: list[dict] = []
    for offset, row in enumerate(rows[1:], start=2):
        def cell(key: str):
            i = index[key]
            return row[i] if i < len(row) else None

        name = str(cell("项目名称") or "").strip()
        track = str(cell("赛道") or "").strip()
        raw_score = cell("得分")
        score = None
        try:
            if raw_score not in (None, ""):
                score = round(float(str(raw_score).replace("，", "").strip()), 2)
        except (TypeError, ValueError):
            score = None
        parsed.append({"row_no": offset, "name": name, "track": track, "score": score, "raw": raw_score})
    return parsed


def _match_rows(db: Session, event_id: uuid.UUID, track_id: uuid.UUID, parsed: list[dict]) -> list[dict]:
    projects = list(
        db.scalars(select(m.Project).where(m.Project.event_id == event_id, m.Project.deleted_at.is_(None)))
    )
    tracks = {t.id: t for t in db.scalars(select(m.Track).where(m.Track.event_id == event_id))}
    by_name: dict[str, list[m.Project]] = {}
    for project in projects:
        by_name.setdefault(norm_name(project.name), []).append(project)
    matched: list[dict] = []
    for row in parsed:
        out = dict(row)
        out["project_id"] = None
        out["status"] = "matched"
        out["issue"] = None
        candidates = by_name.get(norm_name(row["name"]), [])
        if not row["name"]:
            out["status"] = "mismatched"
            out["issue"] = "项目名称为空"
        elif not candidates:
            out["status"] = "unknown"
            out["issue"] = "系统中没有同名项目"
        elif len(candidates) > 1:
            out["status"] = "mismatched"
            out["issue"] = f"系统中有 {len(candidates)} 个同名项目，请先区分"
        elif row["score"] is None:
            out["status"] = "mismatched"
            out["issue"] = "得分不是数字"
        else:
            project = candidates[0]
            if project.track_id != track_id:
                out["status"] = "mismatched"
                out["issue"] = f"赛道不一致：表中「{row['track'] or '空'}」/ 系统「{tracks[project.track_id].name if project.track_id in tracks else project.track_id}」"
            elif row["track"] and norm_name(row["track"]) not in {
                norm_name(tracks[project.track_id].name) if project.track_id in tracks else "",
                norm_name(tracks[project.track_id].code) if project.track_id in tracks else "",
            }:
                out["status"] = "mismatched"
                out["issue"] = f"赛道不一致：表中「{row['track']}」/ 系统「{tracks[project.track_id].name if project.track_id in tracks else row['track']}」"
            else:
                out["project_id"] = project.id
        matched.append(out)
    return matched


def preview_import(db: Session, event_id: uuid.UUID, track_id: uuid.UUID, file_name: str, content: bytes) -> dict:
    parsed = parse_score_file(file_name, content)
    rows = _match_rows(db, event_id, track_id, parsed)
    return {
        "file_name": file_name,
        "file_sha256": hashlib.sha256(content).hexdigest(),
        "match_count": sum(1 for r in rows if r["status"] == "matched"),
        "mismatch_count": sum(1 for r in rows if r["status"] == "mismatched"),
        "unknown_count": sum(1 for r in rows if r["status"] == "unknown"),
        "rows": [
            {
                "row_no": r["row_no"],
                "name": r["name"],
                "track": r["track"],
                "score": r["score"],
                "status": r["status"],
                "issue": r["issue"],
                "project_id": str(r["project_id"]) if r["project_id"] else None,
            }
            for r in rows
        ],
    }


def _snapshot_rows(db: Session, snapshot: m.ScoreSnapshot) -> list[m.ScoreRow]:
    return list(
        db.scalars(
            select(m.ScoreRow)
            .where(m.ScoreRow.snapshot_id == snapshot.id, m.ScoreRow.deleted_at.is_(None))
            .order_by(m.ScoreRow.row_no.asc())
        )
    )


def _rank_map(rows: Iterable[m.ScoreRow]) -> dict[str, dict]:
    scored = [(str(r.project_id), as_float(r.raw_score)) for r in rows if r.project_id and r.raw_score is not None]
    scored.sort(key=lambda x: (-x[1], x[0]))
    out: dict[str, dict] = {}
    last_score = None
    last_rank = 0
    for i, (pid, score) in enumerate(scored, start=1):
        rank = last_rank if score == last_score else i
        out[pid] = {"rank": rank, "score": score}
        last_score, last_rank = score, rank
    return out


def snapshot_rank_diff(old: m.ScoreSnapshot | None, new: m.ScoreSnapshot, old_rows, new_rows) -> list[dict]:
    old_rank = _rank_map(old_rows) if old else {}
    new_rank = _rank_map(new_rows)
    affected = []
    for pid in sorted(set(old_rank) | set(new_rank), key=lambda x: new_rank.get(x, {}).get("rank", 999)):
        o = old_rank.get(pid, {})
        n = new_rank.get(pid, {})
        o_rank, n_rank = o.get("rank"), n.get("rank")
        o_award = o_rank is not None and o_rank <= new.award_slots
        n_award = n_rank is not None and n_rank <= new.award_slots
        o_qualified = o_rank is not None and o_rank <= new.finalist_cutoff
        n_qualified = n_rank is not None and n_rank <= new.finalist_cutoff
        if o_rank != n_rank or o_award != n_award or o_qualified != n_qualified:
            affected.append(
                {
                    "project_id": pid,
                    "old_rank": o_rank,
                    "new_rank": n_rank,
                    "old_award": o_award,
                    "new_award": n_award,
                    "old_qualified": o_qualified,
                    "new_qualified": n_qualified,
                }
            )
    return affected


def create_snapshot(
    db: Session,
    *,
    event_id: uuid.UUID,
    track_id: uuid.UUID,
    file_name: str,
    content: bytes,
    rule_version: str,
    confirmed_by: str,
    published_at: datetime,
    actor: str,
    note: str | None = None,
    previous: m.ScoreSnapshot | None = None,
    award_slots: int = 3,
    finalist_cutoff: int = 6,
) -> tuple[m.ScoreSnapshot, list[m.ScoreRow], list[dict]]:
    if previous is None:
        dup = db.scalars(
            select(m.ScoreSnapshot).where(
                m.ScoreSnapshot.event_id == event_id,
                m.ScoreSnapshot.track_id == track_id,
                m.ScoreSnapshot.file_sha256 == hashlib.sha256(content).hexdigest(),
                m.ScoreSnapshot.deleted_at.is_(None),
            )
        ).first()
        if dup is not None:
            raise ScoreFileError(f"同一份文件已导入过（{dup.source_file_name} v{dup.version_no}），如需更正请用「修正」生成新版本")
    parsed = parse_score_file(file_name, content)
    rows = _match_rows(db, event_id, track_id, parsed)
    max_version = db.scalar(
        select(func.coalesce(func.max(m.ScoreSnapshot.version_no), 0)).where(
            m.ScoreSnapshot.event_id == event_id,
            m.ScoreSnapshot.track_id == track_id,
            m.ScoreSnapshot.deleted_at.is_(None),
        )
    )
    snapshot = m.ScoreSnapshot(
        event_id=event_id,
        track_id=track_id,
        version_no=int(max_version) + 1,
        source_file_name=file_name,
        file_sha256=hashlib.sha256(content).hexdigest(),
        rule_version=rule_version,
        confirmed_by=confirmed_by,
        published_at=published_at,
        status="published",
        supersedes_id=previous.id if previous else None,
        note=note,
        award_slots=award_slots,
        finalist_cutoff=finalist_cutoff,
        created_by=actor,
    )
    db.add(snapshot)
    db.flush()
    stored: list[m.ScoreRow] = []
    for row in rows:
        record = m.ScoreRow(
            snapshot_id=snapshot.id,
            row_no=row["row_no"],
            raw_name=row["name"],
            raw_track=row["track"],
            raw_score=row["score"],
            project_id=row["project_id"],
            status=row["status"],
            issue=row["issue"],
            created_by=actor,
        )
        db.add(record)
        stored.append(record)
    old_rows: list[m.ScoreRow] = []
    affected: list[dict] = []
    if previous is not None:
        previous.status = "superseded"
        db.flush()
        old_rows = _snapshot_rows(db, previous)
        db.flush()
        affected = snapshot_rank_diff(previous, snapshot, old_rows, stored)
    db.add(
        m.AuditLog(
            event_id=event_id,
            entity="score_snapshot",
            entity_id=str(snapshot.id),
            action="revise" if previous else "import",
            before={"version_no": previous.version_no} if previous else None,
            after={"version_no": snapshot.version_no, "affected": affected},
            actor=actor,
            at=utcnow(),
        )
    )
    return snapshot, stored, affected


def snapshot_detail(db: Session, snapshot: m.ScoreSnapshot) -> dict:
    rows = _snapshot_rows(db, snapshot)
    tracks = db.get(m.Track, snapshot.track_id)
    out_rows = []
    for row in rows:
        demo = None
        if row.project_id:
            project = db.get(m.Project, row.project_id)
            demo = demo_verified(db, project) if project else None
        out_rows.append(
            {
                "row_no": row.row_no,
                "name": row.raw_name,
                "track": row.raw_track,
                "score": as_float(row.raw_score),
                "status": row.status,
                "issue": row.issue,
                "project_id": str(row.project_id) if row.project_id else None,
                "demo_verified": bool(demo and demo["verified"]) if demo else False,
                "demo": demo,
            }
        )
    return {
        "id": str(snapshot.id),
        "version_no": snapshot.version_no,
        "track_id": str(snapshot.track_id),
        "track_name": tracks.name if tracks else None,
        "source_file_name": snapshot.source_file_name,
        "file_sha256": snapshot.file_sha256,
        "rule_version": snapshot.rule_version,
        "confirmed_by": snapshot.confirmed_by,
        "published_at": snapshot.published_at.isoformat(),
        "status": snapshot.status,
        "supersedes_id": str(snapshot.supersedes_id) if snapshot.supersedes_id else None,
        "note": snapshot.note,
        "award_slots": snapshot.award_slots,
        "finalist_cutoff": snapshot.finalist_cutoff,
        "rows": out_rows,
    }


# ---------------------------------------------------------------- 评分与权重
def round_dimensions(db: Session, round_id: uuid.UUID) -> list[m.ScoringDimension]:
    return list(
        db.scalars(
            select(m.ScoringDimension)
            .where(m.ScoringDimension.round_id == round_id, m.ScoringDimension.deleted_at.is_(None))
            .order_by(m.ScoringDimension.created_at.asc())
        )
    )


def weight_sum(dimensions: Iterable[m.ScoringDimension]) -> int:
    return sum(int(d.weight_bp) for d in dimensions)


def weighted_total(dimensions: list[m.ScoringDimension], scores: dict) -> float:
    total = 0.0
    for dim in dimensions:
        value = scores.get(dim.code)
        if value is None:
            raise ValueError(f"缺少维度 {dim.code} 的分数")
        value = float(value)
        if value < 0 or value > float(dim.max_score):
            raise ValueError(f"维度 {dim.code} 分数需在 0–{dim.max_score}")
        total += value * int(dim.weight_bp) / 10000.0
    return round(total, 2)


def valid_scores(db: Session, round_id: uuid.UUID, project_id: uuid.UUID) -> list[m.JudgeScore]:
    return list(
        db.scalars(
            select(m.JudgeScore).where(
                m.JudgeScore.round_id == round_id,
                m.JudgeScore.project_id == project_id,
                m.JudgeScore.valid.is_(True),
                m.JudgeScore.deleted_at.is_(None),
            )
        )
    )


def assignments_for(db: Session, round_id: uuid.UUID, project_id: uuid.UUID) -> list[m.Assignment]:
    return list(
        db.scalars(
            select(m.Assignment).where(
                m.Assignment.round_id == round_id,
                m.Assignment.project_id == project_id,
                m.Assignment.deleted_at.is_(None),
            )
        )
    )


def round_state(db: Session, scoring_round: m.ScoringRound, project_id: uuid.UUID) -> dict:
    assigned = assignments_for(db, scoring_round.id, project_id)
    scores = valid_scores(db, scoring_round.id, project_id)
    submitted = {s.judge_id for s in scores}
    missing = [a.judge_id for a in assigned if a.judge_id not in submitted]
    state = "ready"
    avg = None
    if not assigned:
        state = "no_judges"
    elif missing:
        state = "incomplete"
    else:
        avg = round(statistics.fmean(as_float(s.raw_total) for s in scores), 2)
    return {
        "state": state,
        "raw_score": avg,
        "judge_count": len(assigned),
        "submitted_count": len(scores),
        "missing_judges": missing,
    }


def market_results(db: Session, scoring_round: m.ScoringRound) -> list[dict]:
    projects = list(
        db.scalars(
            select(m.Project).where(
                m.Project.event_id == scoring_round.event_id,
                m.Project.track_id == scoring_round.track_id,
                m.Project.deleted_at.is_(None),
                m.Project.stage != "withdrawn",
            ).order_by(m.Project.created_at.asc())
        )
    )
    votes = dict(
        db.execute(
            select(m.MarketVote.project_id, func.count(m.MarketVote.id))
            .where(m.MarketVote.round_id == scoring_round.id)
            .group_by(m.MarketVote.project_id)
        ).all()
    )
    items = [{"project_id": p.id, "project_name": p.name, "votes": int(votes.get(p.id, 0))} for p in projects]
    items.sort(key=lambda x: (-x["votes"], x["project_name"]))
    bonus_map = scoring_round.bonus_map or {}
    last_votes = None
    last_rank = 0
    for i, item in enumerate(items, start=1):
        rank = last_rank if item["votes"] == last_votes and item["votes"] > 0 else i
        item["rank"] = rank
        raw_bonus = bonus_map.get(str(rank)) if scoring_round.market_bonus_enabled else 0
        item["bonus"] = float(raw_bonus or 0)
        last_votes, last_rank = item["votes"], rank
    return items


def round_result(db: Session, scoring_round: m.ScoringRound, project_id: uuid.UUID, market: list[dict] | None = None) -> dict:
    state = round_state(db, scoring_round, project_id)
    market = market if market is not None else market_results(db, scoring_round)
    row = next((x for x in market if x["project_id"] == project_id), None)
    bonus = float(row["bonus"]) if row else 0.0
    market_rank = row["rank"] if row else None
    votes = row["votes"] if row else 0
    raw = state["raw_score"]
    total = None if raw is None else round(raw + bonus, 2)
    return {
        **state,
        "raw_score": raw,
        "bonus": bonus if raw is not None else 0.0,
        "total": total,
        "market_rank": market_rank,
        "market_votes": votes,
        "bonus_applied": bool(scoring_round.market_bonus_enabled) and raw is not None,
    }


def active_tie_rule(db: Session, event_id: uuid.UUID, round_id: uuid.UUID) -> m.TieRule | None:
    return db.scalars(
        select(m.TieRule)
        .where(
            m.TieRule.event_id == event_id,
            m.TieRule.active.is_(True),
            m.TieRule.deleted_at.is_(None),
            ((m.TieRule.round_id == round_id) | (m.TieRule.round_id.is_(None))),
        )
        .order_by(m.TieRule.registered_at.desc())
    ).first()


def _rule_sort_key(rule: m.TieRule | None):
    if rule is None:
        return None
    kind = rule.rule_type
    if kind == "raw_score_desc":
        return lambda row: (-(row["raw_score"] or -1), -(row["market_votes"] or 0), row["project_name"])
    if kind == "market_votes_desc":
        return lambda row: (-(row["market_votes"] or 0), -(row["raw_score"] or -1), row["project_name"])
    return lambda row: (row["project_name"],)


def latest_snapshot_version(db: Session, event_id: uuid.UUID, track_id: uuid.UUID) -> int | None:
    value = db.scalar(
        select(func.max(m.ScoreSnapshot.version_no)).where(
            m.ScoreSnapshot.event_id == event_id,
            m.ScoreSnapshot.track_id == track_id,
            m.ScoreSnapshot.status != "draft",
            m.ScoreSnapshot.deleted_at.is_(None),
        )
    )
    return int(value) if value is not None else None


def leaderboard(db: Session, scoring_round: m.ScoringRound, track_id: uuid.UUID | None = None) -> dict:
    track_id = track_id or scoring_round.track_id
    track = db.get(m.Track, track_id)
    projects = list(
        db.scalars(
            select(m.Project).where(
                m.Project.event_id == scoring_round.event_id,
                m.Project.track_id == track_id,
                m.Project.deleted_at.is_(None),
                m.Project.stage != "withdrawn",
            ).order_by(m.Project.created_at.asc())
        )
    )
    market = market_results(db, scoring_round)
    market_by_project = {x["project_id"]: x for x in market}
    rows = []
    for project in projects:
        result = round_result(db, scoring_round, project.id, market=market)
        rows.append(
            {
                "project_id": str(project.id),
                "project_name": project.name,
                "team_id": str(project.team_id),
                "stage": project.stage,
                "state": result["state"],
                "raw_score": result["raw_score"],
                "bonus": result["bonus"],
                "total": result["total"],
                "market_rank": result["market_rank"],
                "market_votes": result["market_votes"],
            }
        )
    scored = [r for r in rows if r["total"] is not None]
    unscored = [r for r in rows if r["total"] is None]
    scored.sort(key=lambda r: (-(r["total"] or 0), -(r["raw_score"] or 0), r["project_name"]))
    rule = active_tie_rule(db, scoring_round.event_id, scoring_round.id)
    tie_pending = False
    tie_groups: list[list[str]] = []
    if rule is not None:
        scored.sort(key=_rule_sort_key(rule))
    # 已裁定的同分组按负责人给出的顺序回写
    resolved = list(
        db.scalars(
            select(m.Adjudication).where(
                m.Adjudication.round_id == scoring_round.id,
                m.Adjudication.track_id == track_id,
                m.Adjudication.status == "resolved",
                m.Adjudication.deleted_at.is_(None),
            )
        )
    )
    manual: dict[str, int] = {}
    for record in resolved:
        for idx, pid in enumerate(record.project_ids or []):
            manual[str(pid)] = idx
    if manual:
        by_total: dict[float, list[dict]] = {}
        for row in scored:
            by_total.setdefault(row["total"], []).append(row)
        rebuilt: list[dict] = []
        for total in sorted(by_total, reverse=True):
            group = by_total[total]
            if any(r["project_id"] in manual for r in group):
                group = sorted(group, key=lambda r: manual.get(r["project_id"], 10 ** 6))
            rebuilt.extend(group)
        scored = rebuilt
    ordered = scored + unscored
    rank = 0
    last_total = None
    for i, row in enumerate(ordered, start=1):
        if row["total"] is None:
            row["rank"] = None
            row["qualified"] = False
            row["award"] = False
            continue
        if row["total"] != last_total:
            rank = i
        row["rank"] = rank
        row["qualified"] = rank <= scoring_round.finalist_cutoff
        row["award"] = rank <= scoring_round.award_slots
        last_total = row["total"]
    # 同分检测（只在计分项目内，且分数相同者为同组）
    groups: dict[float, list[dict]] = {}
    for row in scored:
        groups.setdefault(row["total"], []).append(row)
    for total, members in groups.items():
        if len(members) > 1:
            names = [x["project_name"] for x in members if x["qualified"] or x["award"]]
            if names:
                tie_groups.append([x["project_id"] for x in members])
    adjudications = []
    if tie_groups:
        existing = list(
            db.scalars(
                select(m.Adjudication).where(
                    m.Adjudication.round_id == scoring_round.id,
                    m.Adjudication.track_id == track_id,
                    m.Adjudication.status == "pending",
                    m.Adjudication.deleted_at.is_(None),
                )
            )
        )
        for group in tie_groups:
            key = set(group)
            match = next((a for a in existing if set(a.project_ids or []) == key), None)
            if rule is None:
                tie_pending = True
            if match is None and rule is None:
                record = m.Adjudication(
                    event_id=scoring_round.event_id,
                    round_id=scoring_round.id,
                    track_id=track_id,
                    project_ids=group,
                    reason="同分且没有登记裁定规则，需赛事负责人裁定",
                    status="pending",
                    created_by="system",
                )
                db.add(record)
                db.flush()
                match = record
            if match is not None:
                adjudications.append(
                    {
                        "id": str(match.id),
                        "status": match.status,
                        "project_ids": match.project_ids,
                        "decided_by": match.decided_by,
                        "decision": match.decision,
                    }
                )
    return {
        "round_id": str(scoring_round.id),
        "round_name": scoring_round.name,
        "kind": scoring_round.kind,
        "track_id": str(track_id),
        "track_name": track.name if track else None,
        "score_version": latest_snapshot_version(db, scoring_round.event_id, track_id),
        "rule": None
        if rule is None
        else {
            "id": str(rule.id),
            "name": rule.name,
            "rule_type": rule.rule_type,
            "rule_version": rule.rule_version,
        },
        "tie_pending": tie_pending,
        "adjudications": adjudications,
        "rows": ordered,
    }