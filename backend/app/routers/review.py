"""轮次、评分维度与权重、评委分配与评分、封榜、市集投票、榜单与同分裁定。"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .. import services as svc
from ..db import get_db
from ..deps import Actor, admin_only, current_actor
from ..schemas import (
    AdjudicationResolveIn, AssignmentsPut, BonusConfigIn, DimensionsPut, MarketVoteIn, RoundCreate,
    ScoreSubmit, SealIn, TieRuleIn,
)

router = APIRouter()


def _uuid(value: str, label: str = "id") -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "invalid_uuid", "field": label})


def _round(db: Session, round_id: str) -> m.ScoringRound:
    scoring_round = db.get(m.ScoringRound, _uuid(round_id, "round_id"))
    if scoring_round is None or scoring_round.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "round_not_found"})
    return scoring_round


def _project(db: Session, project_id: UUID | str) -> m.Project:
    project = db.get(m.Project, project_id if isinstance(project_id, UUID) else _uuid(str(project_id), "project_id"))
    if project is None or project.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    return project


@router.post("/rounds", status_code=201)
def create_round(payload: RoundCreate, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    scoring_round = m.ScoringRound(**payload.model_dump(), created_by=actor.id)
    db.add(scoring_round)
    db.commit()
    return {"id": str(scoring_round.id), "name": scoring_round.name, "kind": scoring_round.kind, "seq": scoring_round.seq}


@router.get("/rounds")
def list_rounds(event_id: str, track_id: str | None = None, db: Session = Depends(get_db)):
    stmt = select(m.ScoringRound).where(
        m.ScoringRound.event_id == _uuid(event_id, "event_id"), m.ScoringRound.deleted_at.is_(None)
    )
    if track_id:
        stmt = stmt.where(m.ScoringRound.track_id == _uuid(track_id, "track_id"))
    rounds = list(db.scalars(stmt.order_by(m.ScoringRound.seq.asc())))
    tracks = {t.id: t for t in db.scalars(select(m.Track).where(m.Track.event_id == _uuid(event_id, "event_id")))}
    out = []
    for scoring_round in rounds:
        dims = svc.round_dimensions(db, scoring_round.id)
        out.append(
            {
                "id": str(scoring_round.id),
                "name": scoring_round.name,
                "kind": scoring_round.kind,
                "seq": scoring_round.seq,
                "track_id": str(scoring_round.track_id),
                "track_name": tracks[scoring_round.track_id].name if scoring_round.track_id in tracks else None,
                "sealed_at": scoring_round.sealed_at.isoformat() if scoring_round.sealed_at else None,
                "market_bonus_enabled": scoring_round.market_bonus_enabled,
                "market_single_choice": scoring_round.market_single_choice,
                "bonus_map": scoring_round.bonus_map or {},
                "finalist_cutoff": scoring_round.finalist_cutoff,
                "award_slots": scoring_round.award_slots,
                "weight_sum": svc.weight_sum(dims),
                "dimension_count": len(dims),
            }
        )
    return out


@router.get("/rounds/{round_id}")
def get_round(round_id: str, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    scoring_round = _round(db, round_id)
    dims = svc.round_dimensions(db, scoring_round.id)
    assignments = list(
        db.scalars(
            select(m.Assignment).where(m.Assignment.round_id == scoring_round.id, m.Assignment.deleted_at.is_(None))
        )
    )
    projects = list(
        db.scalars(
            select(m.Project).where(
                m.Project.event_id == scoring_round.event_id,
                m.Project.track_id == scoring_round.track_id,
                m.Project.deleted_at.is_(None),
            ).order_by(m.Project.created_at.asc())
        )
    )
    market = svc.market_results(db, scoring_round)
    return {
        "id": str(scoring_round.id),
        "name": scoring_round.name,
        "kind": scoring_round.kind,
        "seq": scoring_round.seq,
        "event_id": str(scoring_round.event_id),
        "track_id": str(scoring_round.track_id),
        "sealed_at": scoring_round.sealed_at.isoformat() if scoring_round.sealed_at else None,
        "sealed_by": scoring_round.sealed_by,
        "market_bonus_enabled": scoring_round.market_bonus_enabled,
        "market_single_choice": scoring_round.market_single_choice,
        "bonus_map": scoring_round.bonus_map or {},
        "finalist_cutoff": scoring_round.finalist_cutoff,
        "award_slots": scoring_round.award_slots,
        "weight_sum": svc.weight_sum(dims),
        "dimensions": [
            {"id": str(d.id), "code": d.code, "name": d.name, "weight_bp": d.weight_bp, "max_score": d.max_score}
            for d in dims
        ],
        "assignments": [
            {"id": str(a.id), "project_id": str(a.project_id), "judge_id": a.judge_id, "judge_name": a.judge_name}
            for a in assignments
        ],
        "projects": [
            {
                "id": str(p.id),
                "name": p.name,
                "stage": p.stage,
                **svc.round_result(db, scoring_round, p.id, market=market),
            }
            for p in projects
        ],
    }


@router.put("/rounds/{round_id}/dimensions")
def put_dimensions(
    round_id: str, payload: DimensionsPut, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)
):
    scoring_round = _round(db, round_id)
    total = sum(d.weight_bp for d in payload.dimensions)
    if total != 10000:
        raise HTTPException(
            status_code=422,
            detail={"code": "weight_sum_invalid", "weight_sum": total, "expected": 10000,
                    "message": f"评分维度权重合计必须为 100%，当前为 {total / 100:.2f}%"},
        )
    if not payload.dimensions:
        raise HTTPException(status_code=422, detail={"code": "dimensions_empty"})
    existing = svc.round_dimensions(db, scoring_round.id)
    for dim in existing:
        db.delete(dim)
    db.flush()
    for dim in payload.dimensions:
        db.add(
            m.ScoringDimension(
                round_id=scoring_round.id, code=dim.code, name=dim.name, weight_bp=dim.weight_bp,
                max_score=dim.max_score, created_by=actor.id,
            )
        )
    db.add(
        m.AuditLog(
            event_id=scoring_round.event_id, entity="scoring_round", entity_id=str(scoring_round.id),
            action="set_dimensions", before={"dimensions": len(existing)},
            after={"dimensions": [d.model_dump() for d in payload.dimensions], "weight_sum": total},
            actor=actor.id, at=svc.utcnow(),
        )
    )
    db.commit()
    return {"round_id": str(scoring_round.id), "weight_sum": total, "dimensions": len(payload.dimensions)}


@router.put("/rounds/{round_id}/assignments")
def put_assignments(
    round_id: str, payload: AssignmentsPut, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)
):
    scoring_round = _round(db, round_id)
    for item in payload.assignments:
        project = _project(db, item.project_id)
        if project.event_id != scoring_round.event_id or project.track_id != scoring_round.track_id:
            raise HTTPException(status_code=422, detail={"code": "project_out_of_track", "project_id": str(project.id)})
        state = svc.demo_verified(db, project)
        if not state["verified"]:
            raise HTTPException(
                status_code=409,
                detail={"code": "demo_not_verified", "project_id": str(project.id), "project_stage": project.stage},
            )
    for item in payload.assignments:
        exists = db.scalars(
            select(m.Assignment).where(
                m.Assignment.round_id == scoring_round.id,
                m.Assignment.project_id == item.project_id,
                m.Assignment.judge_id == item.judge_id,
            )
        ).first()
        if exists is None:
            db.add(
                m.Assignment(
                    round_id=scoring_round.id, project_id=item.project_id, judge_id=item.judge_id,
                    judge_name=item.judge_name, created_by=actor.id,
                )
            )
    db.commit()
    count = db.scalar(select(svc.func.count(m.Assignment.id)).where(m.Assignment.round_id == scoring_round.id))
    return {"round_id": str(scoring_round.id), "assignment_count": int(count or 0)}


@router.patch("/rounds/{round_id}")
def patch_round(
    round_id: str, payload: BonusConfigIn, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)
):
    scoring_round = _round(db, round_id)
    before = {
        "market_bonus_enabled": scoring_round.market_bonus_enabled,
        "bonus_map": scoring_round.bonus_map or {},
        "finalist_cutoff": scoring_round.finalist_cutoff,
        "award_slots": scoring_round.award_slots,
    }
    data = payload.model_dump(exclude_none=True)
    for key, value in data.items():
        setattr(scoring_round, key, value)
    db.add(
        m.AuditLog(
            event_id=scoring_round.event_id, entity="scoring_round", entity_id=str(scoring_round.id),
            action="update_config", before=before, after=data, actor=actor.id, at=svc.utcnow(),
        )
    )
    db.commit()
    return {"id": str(scoring_round.id), **data}


@router.post("/rounds/{round_id}/seal")
def seal_round(round_id: str, payload: SealIn, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    scoring_round = _round(db, round_id)
    if scoring_round.sealed_at is not None:
        raise HTTPException(status_code=409, detail={"code": "already_sealed", "sealed_at": scoring_round.sealed_at.isoformat()})
    scoring_round.sealed_at = svc.utcnow()
    scoring_round.sealed_by = payload.sealed_by or actor.id
    db.commit()
    return {"id": str(scoring_round.id), "sealed_at": scoring_round.sealed_at.isoformat()}


@router.get("/rounds/{round_id}/projects")
def judge_projects(round_id: str, judge_id: str | None = None, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    scoring_round = _round(db, round_id)
    target = judge_id or actor.id
    if actor.role == "judge" and target != actor.id:
        raise HTTPException(status_code=403, detail={"code": "judge_can_only_view_own"})
    assignments = list(
        db.scalars(
            select(m.Assignment).where(
                m.Assignment.round_id == scoring_round.id,
                m.Assignment.judge_id == target,
                m.Assignment.deleted_at.is_(None),
            )
        )
    )
    out = []
    for assignment in assignments:
        project = _project(db, assignment.project_id)
        own = db.scalars(
            select(m.JudgeScore).where(
                m.JudgeScore.round_id == scoring_round.id,
                m.JudgeScore.project_id == project.id,
                m.JudgeScore.judge_id == target,
                m.JudgeScore.valid.is_(True),
            )
        ).first()
        state = svc.round_state(db, scoring_round, project.id)
        out.append(
            {
                "project_id": str(project.id),
                "project_name": project.name,
                "stage": project.stage,
                "my_score": svc.as_float(own.raw_total) if own else None,
                "my_dimension_scores": own.dimension_scores if own else None,
                "state": state["state"],
                "submitted_count": state["submitted_count"],
                "judge_count": state["judge_count"],
            }
        )
    return {
        "round_id": str(scoring_round.id),
        "round_name": scoring_round.name,
        "sealed_at": scoring_round.sealed_at.isoformat() if scoring_round.sealed_at else None,
        "dimensions": [
            {"code": d.code, "name": d.name, "weight_bp": d.weight_bp, "max_score": d.max_score}
            for d in svc.round_dimensions(db, scoring_round.id)
        ],
        "projects": out,
    }


@router.post("/rounds/{round_id}/scores", status_code=201)
def submit_score(
    round_id: str, payload: ScoreSubmit, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)
):
    scoring_round = _round(db, round_id)
    if scoring_round.sealed_at is not None:
        raise HTTPException(status_code=409, detail={"code": "round_sealed", "sealed_at": scoring_round.sealed_at.isoformat()})
    judge_id = payload.judge_id or actor.id
    if actor.role == "judge" and judge_id != actor.id:
        raise HTTPException(status_code=403, detail={"code": "judge_can_only_score_self"})
    project = _project(db, payload.project_id)
    if project.event_id != scoring_round.event_id or project.track_id != scoring_round.track_id:
        raise HTTPException(status_code=422, detail={"code": "project_out_of_track"})
    try:
        svc.assert_demo_gate(db, project)
    except svc.DemoGateError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "demo_not_verified",
                "project_id": str(project.id),
                "project_stage": exc.state["stage"],
                "verified": exc.state["verified"],
                "checked_at": exc.state["checked_at"],
                "result": exc.state["result"],
            },
        )
    assigned = db.scalars(
        select(m.Assignment).where(
            m.Assignment.round_id == scoring_round.id,
            m.Assignment.project_id == project.id,
            m.Assignment.judge_id == judge_id,
            m.Assignment.deleted_at.is_(None),
        )
    ).first()
    if assigned is None:
        raise HTTPException(status_code=403, detail={"code": "not_assigned", "project_id": str(project.id), "judge_id": judge_id})
    dims = svc.round_dimensions(db, scoring_round.id)
    if not dims or svc.weight_sum(dims) != 10000:
        raise HTTPException(status_code=409, detail={"code": "round_weights_incomplete", "weight_sum": svc.weight_sum(dims)})
    try:
        total = svc.weighted_total(dims, payload.dimension_scores)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "score_invalid", "message": str(exc)})
    previous = db.scalars(
        select(m.JudgeScore).where(
            m.JudgeScore.round_id == scoring_round.id,
            m.JudgeScore.project_id == project.id,
            m.JudgeScore.judge_id == judge_id,
            m.JudgeScore.valid.is_(True),
        )
    ).first()
    version = 1
    before = None
    if previous is not None:
        version = previous.version_no + 1
        before = {"version_no": previous.version_no, "raw_total": svc.as_float(previous.raw_total)}
        previous.valid = False
        db.flush()
    record = m.JudgeScore(
        round_id=scoring_round.id,
        project_id=project.id,
        judge_id=judge_id,
        version_no=version,
        valid=True,
        dimension_scores=payload.dimension_scores,
        raw_total=total,
        comment=payload.comment,
        submitted_at=svc.utcnow(),
        created_by=actor.id,
    )
    db.add(record)
    db.flush()
    if previous is not None:
        previous.superseded_by_id = record.id
    db.add(
        m.AuditLog(
            event_id=scoring_round.event_id, entity="judge_score", entity_id=str(record.id),
            action="rescore" if previous else "score", before=before,
            after={"version_no": version, "raw_total": total}, actor=actor.id, at=svc.utcnow(),
        )
    )
    db.commit()
    return {
        "id": str(record.id),
        "version_no": record.version_no,
        "raw_total": svc.as_float(record.raw_total),
        "valid": True,
        "supersedes_id": str(previous.id) if previous else None,
        "state": svc.round_state(db, scoring_round, project.id),
    }


@router.get("/rounds/{round_id}/scores")
def list_scores(
    round_id: str,
    judge_id: str | None = None,
    project_id: str | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(current_actor),
):
    scoring_round = _round(db, round_id)
    target = judge_id or actor.id
    if actor.role == "judge" and target != actor.id and scoring_round.sealed_at is None:
        raise HTTPException(status_code=403, detail={"code": "scores_hidden_before_seal"})
    stmt = select(m.JudgeScore).where(m.JudgeScore.round_id == scoring_round.id, m.JudgeScore.deleted_at.is_(None))
    if actor.role == "judge" or judge_id:
        stmt = stmt.where(m.JudgeScore.judge_id == target)
    if project_id:
        stmt = stmt.where(m.JudgeScore.project_id == _uuid(project_id, "project_id"))
    rows = list(db.scalars(stmt.order_by(m.JudgeScore.submitted_at.asc())))
    return [
        {
            "id": str(r.id),
            "project_id": str(r.project_id),
            "judge_id": r.judge_id,
            "version_no": r.version_no,
            "valid": r.valid,
            "raw_total": svc.as_float(r.raw_total),
            "dimension_scores": r.dimension_scores,
            "comment": r.comment,
            "submitted_at": r.submitted_at.isoformat(),
            "superseded_by_id": str(r.superseded_by_id) if r.superseded_by_id else None,
        }
        for r in rows
    ]


@router.post("/rounds/{round_id}/market-votes", status_code=201)
def market_vote(
    round_id: str, payload: MarketVoteIn, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)
):
    scoring_round = _round(db, round_id)
    if scoring_round.sealed_at is not None:
        raise HTTPException(status_code=409, detail={"code": "round_sealed"})
    project = _project(db, payload.project_id)
    if project.event_id != scoring_round.event_id or project.track_id != scoring_round.track_id:
        raise HTTPException(status_code=422, detail={"code": "project_out_of_track"})
    if not (payload.voter_key or "").strip():
        raise HTTPException(status_code=422, detail={"code": "voter_key_required"})
    existing = db.scalars(
        select(m.MarketVote).where(
            m.MarketVote.round_id == scoring_round.id, m.MarketVote.voter_key == payload.voter_key
        )
    ).first()
    if existing is not None and scoring_round.market_single_choice:
        existing.project_id = project.id
    else:
        db.add(m.MarketVote(round_id=scoring_round.id, project_id=project.id, voter_key=payload.voter_key, created_by=actor.id))
    db.commit()
    return {
        "round_id": str(scoring_round.id),
        "single_choice": scoring_round.market_single_choice,
        "results": [
            {"project_id": str(x["project_id"]), "project_name": x["project_name"], "votes": x["votes"], "rank": x["rank"], "bonus": x["bonus"]}
            for x in svc.market_results(db, scoring_round)
        ],
    }


@router.get("/rounds/{round_id}/market-results")
def get_market_results(round_id: str, db: Session = Depends(get_db)):
    scoring_round = _round(db, round_id)
    return {
        "round_id": str(scoring_round.id),
        "round_name": scoring_round.name,
        "single_choice": scoring_round.market_single_choice,
        "bonus_enabled": scoring_round.market_bonus_enabled,
        "bonus_map": scoring_round.bonus_map or {},
        "results": [
            {"project_id": str(x["project_id"]), "project_name": x["project_name"], "votes": x["votes"], "rank": x["rank"], "bonus": x["bonus"]}
            for x in svc.market_results(db, scoring_round)
        ],
    }


@router.get("/rounds/{round_id}/leaderboard")
def get_leaderboard(round_id: str, track_id: str | None = None, db: Session = Depends(get_db)):
    scoring_round = _round(db, round_id)
    result = svc.leaderboard(db, scoring_round, _uuid(track_id, "track_id") if track_id else None)
    db.commit()
    return result


@router.post("/tie-rules", status_code=201)
def create_tie_rule(payload: TieRuleIn, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    rule = m.TieRule(**payload.model_dump(), registered_at=svc.utcnow(), created_by=actor.id)
    db.add(rule)
    db.commit()
    return {"id": str(rule.id), "name": rule.name, "rule_type": rule.rule_type, "rule_version": rule.rule_version}


@router.post("/adjudications/{adjudication_id}/resolve")
def resolve_adjudication(
    adjudication_id: str, payload: AdjudicationResolveIn, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)
):
    record = db.get(m.Adjudication, _uuid(adjudication_id, "adjudication_id"))
    if record is None or record.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "adjudication_not_found"})
    record.status = "resolved"
    record.decided_by = payload.decided_by or actor.id
    record.decided_at = svc.utcnow()
    record.decision = payload.decision
    record.note = payload.note
    if payload.ordered_project_ids:
        record.project_ids = [str(pid) for pid in payload.ordered_project_ids]
    db.add(
        m.AuditLog(
            event_id=record.event_id, entity="adjudication", entity_id=str(record.id), action="resolve",
            after={"decision": payload.decision, "ordered": record.project_ids}, actor=actor.id, at=svc.utcnow(),
        )
    )
    db.commit()
    return {
        "id": str(record.id),
        "status": record.status,
        "decided_by": record.decided_by,
        "decided_at": record.decided_at.isoformat(),
        "decision": record.decision,
    }