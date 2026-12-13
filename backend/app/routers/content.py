"""活动 / 赛道 / 队伍 / 项目 / Demo 验证接口。"""
from __future__ import annotations

from datetime import timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models as m
from .. import services as svc
from ..db import get_db
from ..deps import Actor, admin_only, current_actor
from ..schemas import (
    DemoCheckCreate, DuplicateConfirm, EventCreate, MemberCreate, ProjectCreate, TeamCreate, TrackCreate,
)

router = APIRouter()


def _uuid(value: str, label: str = "id") -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "invalid_uuid", "field": label})


def _ensure_member_names(names: list[str]) -> None:
    """队员姓名不允许空白；空白姓名会让同名核对失效。"""
    for index, name in enumerate(names):
        if not (name or "").strip():
            raise HTTPException(
                status_code=422, detail={"code": "member_name_required", "field": f"members[{index}].name"}
            )


@router.post("/events", status_code=201)
def create_event(payload: EventCreate, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    event = m.Event(**payload.model_dump(), created_by=actor.id)
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "event_code_exists", "code_value": payload.code})
    return {"id": str(event.id), "name": event.name, "code": event.code, "hackathon_enabled": event.hackathon_enabled}


@router.get("/events")
def list_events(db: Session = Depends(get_db)):
    events = list(db.scalars(select(m.Event).where(m.Event.deleted_at.is_(None)).order_by(m.Event.created_at.asc())))
    out = []
    for event in events:
        out.append(
            {
                "id": str(event.id),
                "name": event.name,
                "code": event.code,
                "timezone": event.timezone,
                "hackathon_enabled": event.hackathon_enabled,
            }
        )
    return out


@router.post("/tracks", status_code=201)
def create_track(payload: TrackCreate, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    track = m.Track(**payload.model_dump(), created_by=actor.id)
    db.add(track)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "track_code_exists", "code_value": payload.code})
    return {"id": str(track.id), "name": track.name, "code": track.code}


@router.get("/tracks")
def list_tracks(event_id: str, db: Session = Depends(get_db)):
    tracks = list(
        db.scalars(
            select(m.Track)
            .where(m.Track.event_id == _uuid(event_id, "event_id"), m.Track.deleted_at.is_(None))
            .order_by(m.Track.sort_order.asc())
        )
    )
    return [{"id": str(t.id), "name": t.name, "code": t.code, "sort_order": t.sort_order} for t in tracks]


def _team_payload(db: Session, team: m.Team, with_members: bool = True) -> dict:
    members = list(
        db.scalars(select(m.TeamMember).where(m.TeamMember.team_id == team.id, m.TeamMember.deleted_at.is_(None)))
    )
    suspects = svc.member_suspects(db, team.event_id, team_id=team.id)
    return {
        "id": str(team.id),
        "event_id": str(team.event_id),
        "name": team.name,
        "code": team.code,
        "members": [
            {
                "id": str(x.id),
                "name": x.name,
                "person_id": str(x.person_id) if x.person_id else None,
                "duplicate_confirmed": x.duplicate_confirmed,
            }
            for x in members
        ]
        if with_members
        else [],
        "duplicate_suspects": suspects,
        "warnings": [
            f"队员「{s['member_name']}」与「{s['other_team_name']}」的「{s['other_member_name']}」疑似重复（{'、'.join(s['reasons'])}），请人工核对"
            for s in suspects
        ],
    }


@router.post("/teams", status_code=201)
def create_team(payload: TeamCreate, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    team = m.Team(event_id=payload.event_id, name=payload.name, code=payload.code, created_by=actor.id)
    _ensure_member_names([member.name for member in payload.members])
    db.add(team)
    db.flush()
    for member in payload.members:
        db.add(m.TeamMember(team_id=team.id, name=member.name.strip(), person_id=member.person_id, role=member.role, created_by=actor.id))
    db.commit()
    return _team_payload(db, team)


@router.get("/teams/{team_id}")
def get_team(team_id: str, db: Session = Depends(get_db)):
    team = db.get(m.Team, _uuid(team_id, "team_id"))
    if team is None or team.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    return _team_payload(db, team)


@router.post("/teams/{team_id}/members", status_code=201)
def add_member(team_id: str, payload: MemberCreate, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    team = db.get(m.Team, _uuid(team_id, "team_id"))
    if team is None:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    _ensure_member_names([payload.name])
    member = m.TeamMember(team_id=team.id, name=payload.name.strip(), person_id=payload.person_id, role=payload.role, created_by=actor.id)
    db.add(member)
    db.commit()
    return _team_payload(db, team)


@router.post("/members/{member_id}/confirm-duplicate", status_code=201)
def confirm_duplicate(
    member_id: str, payload: DuplicateConfirm, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)
):
    member = db.get(m.TeamMember, _uuid(member_id, "member_id"))
    if member is None:
        raise HTTPException(status_code=404, detail={"code": "member_not_found"})
    team = db.get(m.Team, member.team_id)
    member.duplicate_confirmed = True
    record = m.DuplicateConfirmation(
        event_id=team.event_id,
        team_id=team.id,
        member_id=member.id,
        result=payload.result,
        checked_by=payload.checked_by or actor.id,
        checked_at=svc.utcnow(),
        note=payload.note,
        created_by=actor.id,
    )
    db.add(record)
    db.commit()
    return {"id": str(record.id), "result": record.result, "checked_by": record.checked_by, "checked_at": record.checked_at.isoformat()}


@router.post("/projects", status_code=201)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)):
    project = m.Project(**payload.model_dump(), stage="demo_pending", created_by=actor.id)
    db.add(project)
    db.commit()
    return {"id": str(project.id), "name": project.name, "stage": project.stage}


@router.get("/projects")
def list_projects(event_id: str, track_id: str | None = None, db: Session = Depends(get_db)):
    stmt = select(m.Project).where(m.Project.event_id == _uuid(event_id, "event_id"), m.Project.deleted_at.is_(None))
    if track_id:
        stmt = stmt.where(m.Project.track_id == _uuid(track_id, "track_id"))
    projects = list(db.scalars(stmt.order_by(m.Project.created_at.asc())))
    tracks = {t.id: t for t in db.scalars(select(m.Track).where(m.Track.event_id == _uuid(event_id, "event_id")))}
    teams = {t.id: t for t in db.scalars(select(m.Team).where(m.Team.event_id == _uuid(event_id, "event_id")))}
    out = []
    for project in projects:
        state = svc.demo_verified(db, project)
        members = list(db.scalars(select(m.TeamMember).where(m.TeamMember.team_id == project.team_id)))
        suspects = svc.member_suspects(db, project.event_id, team_id=project.team_id)
        checks = svc.demo_checks(db, project.id)
        out.append(
            {
                "id": str(project.id),
                "name": project.name,
                "summary": project.summary,
                "demo_url": project.demo_url,
                "stage": project.stage,
                "track_id": str(project.track_id),
                "track_name": tracks[project.track_id].name if project.track_id in tracks else None,
                "team_id": str(project.team_id),
                "team_name": teams[project.team_id].name if project.team_id in teams else None,
                "demo": state,
                "demo_check_count": len(checks),
                "members": [
                    {"id": str(x.id), "name": x.name, "person_id": str(x.person_id) if x.person_id else None}
                    for x in members
                ],
                "duplicate_warnings": len(suspects),
                "duplicate_suspects": suspects,
            }
        )
    return out


@router.post("/projects/{project_id}/demo-checks", status_code=201)
def create_demo_check(
    project_id: str, payload: DemoCheckCreate, db: Session = Depends(get_db), actor: Actor = Depends(admin_only)
):
    project = db.get(m.Project, _uuid(project_id, "project_id"))
    if project is None:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    checked_at = payload.checked_at or svc.utcnow()
    if checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=timezone.utc)
    previous = svc.latest_demo_check(db, project.id)
    resubmit_of = previous.id if (previous is not None and previous.result == "fail" and project.stage == "demo_returned") else None
    if payload.result == "fail":
        if not (payload.note or "").strip():
            raise HTTPException(status_code=422, detail={"code": "note_required_for_fail", "message": "退回补交必须写明原因"})
        project.stage = "demo_returned"
        due = payload.resubmit_due_at or checked_at + timedelta(days=3)
    else:
        project.stage = "demo_verified"
        due = None
    check = m.DemoCheck(
        project_id=project.id,
        checked_at=checked_at,
        result=payload.result,
        checked_by=payload.checked_by or actor.id,
        note=payload.note,
        resubmit_of_id=resubmit_of,
        resubmit_due_at=due,
        created_by=actor.id,
    )
    db.add(check)
    db.commit()
    return {
        "id": str(check.id),
        "project_id": str(project.id),
        "stage": project.stage,
        "result": check.result,
        "checked_at": check.checked_at.isoformat(),
        "resubmit_of_id": str(check.resubmit_of_id) if check.resubmit_of_id else None,
        "resubmit_due_at": check.resubmit_due_at.isoformat() if check.resubmit_due_at else None,
    }


@router.get("/projects/{project_id}/demo-checks")
def list_demo_checks(project_id: str, db: Session = Depends(get_db)):
    project = db.get(m.Project, _uuid(project_id, "project_id"))
    if project is None:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    checks = svc.demo_checks(db, project.id)
    return {
        "project_id": str(project.id),
        "stage": project.stage,
        "verified": svc.demo_verified(db, project)["verified"],
        "checks": [
            {
                "id": str(c.id),
                "checked_at": c.checked_at.isoformat(),
                "result": c.result,
                "checked_by": c.checked_by,
                "note": c.note,
                "resubmit_of_id": str(c.resubmit_of_id) if c.resubmit_of_id else None,
                "resubmit_due_at": c.resubmit_due_at.isoformat() if c.resubmit_due_at else None,
            }
            for c in checks
        ],
    }