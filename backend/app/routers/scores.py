"""人工成绩导入与版本：预览、发布、修正、追溯。"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .. import services as svc
from ..db import get_db
from ..deps import Actor, admin_only
from ..schemas import ImportCommitMeta

router = APIRouter()


def _uuid(value: str, label: str = "id") -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "invalid_uuid", "field": label})


def _track(db: Session, event_id: UUID, track_id: UUID) -> m.Track:
    track = db.get(m.Track, track_id)
    if track is None or str(track.event_id) != str(event_id):
        raise HTTPException(status_code=404, detail={"code": "track_not_found"})
    return track


@router.post("/score-imports/preview")
async def preview_import(
    event_id: str = Form(...),
    track_id: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: Actor = Depends(admin_only),
):
    event_uuid, track_uuid = _uuid(event_id, "event_id"), _uuid(track_id, "track_id")
    _track(db, event_uuid, track_uuid)
    content = await file.read()
    try:
        return svc.preview_import(db, event_uuid, track_uuid, file.filename or "scores.csv", content)
    except svc.ScoreFileError as exc:
        raise HTTPException(status_code=422, detail={"code": "score_file_invalid", "message": str(exc), "missing": exc.missing})


async def _do_commit(db: Session, actor: Actor, *, event_id: UUID, track_id: UUID, file: UploadFile, form: ImportCommitMeta, previous=None):
    content = await file.read()
    published_at = form.published_at or datetime.now(timezone.utc)
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    try:
        snapshot, rows, affected = svc.create_snapshot(
            db,
            event_id=event_id,
            track_id=track_id,
            file_name=file.filename or "scores.csv",
            content=content,
            rule_version=form.rule_version,
            confirmed_by=form.confirmed_by,
            published_at=published_at,
            actor=actor.id,
            note=form.note,
            previous=previous,
            award_slots=form.award_slots,
            finalist_cutoff=form.finalist_cutoff,
        )
        db.commit()
    except svc.ScoreFileError as exc:
        db.rollback()
        status = 409 if "已导入过" in str(exc) else 422
        raise HTTPException(status_code=status, detail={"code": "score_file_invalid", "message": str(exc), "missing": exc.missing})
    detail = svc.snapshot_detail(db, snapshot)
    detail["affected"] = affected
    detail["mismatched"] = [r for r in detail["rows"] if r["status"] != "matched"]
    return detail


@router.post("/score-imports/commit", status_code=201)
async def commit_import(
    event_id: str = Form(...),
    track_id: str = Form(...),
    rule_version: str = Form(...),
    confirmed_by: str = Form(...),
    published_at: str | None = Form(None),
    note: str | None = Form(None),
    award_slots: int = Form(3),
    finalist_cutoff: int = Form(6),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: Actor = Depends(admin_only),
):
    event_uuid, track_uuid = _uuid(event_id, "event_id"), _uuid(track_id, "track_id")
    _track(db, event_uuid, track_uuid)
    form = ImportCommitMeta(
        rule_version=rule_version,
        confirmed_by=confirmed_by,
        published_at=datetime.fromisoformat(published_at) if published_at else None,
        note=note,
        award_slots=award_slots,
        finalist_cutoff=finalist_cutoff,
    )
    return await _do_commit(db, actor, event_id=event_uuid, track_id=track_uuid, file=file, form=form)


@router.post("/score-snapshots/{snapshot_id}/revise", status_code=201)
async def revise_snapshot(
    snapshot_id: str,
    rule_version: str = Form(...),
    confirmed_by: str = Form(...),
    published_at: str | None = Form(None),
    note: str | None = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: Actor = Depends(admin_only),
):
    previous = db.get(m.ScoreSnapshot, _uuid(snapshot_id, "snapshot_id"))
    if previous is None or previous.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "snapshot_not_found"})
    if previous.supersedes_id is not None:
        # 已不是最新版本，仍允许基于它修正，但提示
        pass
    form = ImportCommitMeta(
        rule_version=rule_version,
        confirmed_by=confirmed_by,
        published_at=datetime.fromisoformat(published_at) if published_at else None,
        note=note,
        award_slots=previous.award_slots,
        finalist_cutoff=previous.finalist_cutoff,
    )
    return await _do_commit(
        db, actor, event_id=previous.event_id, track_id=previous.track_id, file=file, form=form, previous=previous
    )


@router.get("/score-snapshots")
def list_snapshots(event_id: str, track_id: str | None = None, db: Session = Depends(get_db)):
    stmt = select(m.ScoreSnapshot).where(
        m.ScoreSnapshot.event_id == _uuid(event_id, "event_id"), m.ScoreSnapshot.deleted_at.is_(None)
    )
    if track_id:
        stmt = stmt.where(m.ScoreSnapshot.track_id == _uuid(track_id, "track_id"))
    snapshots = list(db.scalars(stmt.order_by(m.ScoreSnapshot.version_no.asc())))
    tracks = {
        t.id: t for t in db.scalars(select(m.Track).where(m.Track.event_id == _uuid(event_id, "event_id")))
    }
    return [
        {
            "id": str(s.id),
            "version_no": s.version_no,
            "track_id": str(s.track_id),
            "track_name": tracks[s.track_id].name if s.track_id in tracks else None,
            "source_file_name": s.source_file_name,
            "file_sha256": s.file_sha256,
            "rule_version": s.rule_version,
            "confirmed_by": s.confirmed_by,
            "published_at": s.published_at.isoformat(),
            "status": s.status,
            "supersedes_id": str(s.supersedes_id) if s.supersedes_id else None,
            "award_slots": s.award_slots,
            "finalist_cutoff": s.finalist_cutoff,
        }
        for s in snapshots
    ]


@router.get("/score-snapshots/{snapshot_id}")
def get_snapshot(snapshot_id: str, db: Session = Depends(get_db)):
    snapshot = db.get(m.ScoreSnapshot, _uuid(snapshot_id, "snapshot_id"))
    if snapshot is None or snapshot.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "snapshot_not_found"})
    detail = svc.snapshot_detail(db, snapshot)
    old_rows = []
    if snapshot.supersedes_id:
        old = db.get(m.ScoreSnapshot, snapshot.supersedes_id)
        if old is not None:
            old_rows = svc._snapshot_rows(db, old)
    detail["affected"] = svc.snapshot_rank_diff(
        db.get(m.ScoreSnapshot, snapshot.supersedes_id) if snapshot.supersedes_id else None,
        snapshot,
        old_rows,
        svc._snapshot_rows(db, snapshot),
    ) if snapshot.supersedes_id else []
    detail["mismatched"] = [r for r in detail["rows"] if r["status"] != "matched"]
    return detail