"""赛事板块数据模型（EVT-08）。

统一约定：id UUID、created_at/created_by/updated_at/deleted_at 软删除、单场活动带 event_id、
时间存 UTC（timestamptz）、分数 Numeric(6,2)、权重用万分位整数（bp）。
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Index, Integer, MetaData, Numeric, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import DB_SCHEMA

SCHEMA = DB_SCHEMA


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class TimestampMixin:
    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Event(TimestampMixin, Base):
    __tablename__ = "event"
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, default="hackathon")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai")
    hackathon_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Track(TimestampMixin, Base):
    __tablename__ = "track"
    __table_args__ = (UniqueConstraint("event_id", "code", name="uq_track_event_code"),)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Person(TimestampMixin, Base):
    """EVT-05 人员与参与记录的本地桩：只存编号与姓名快照。"""
    __tablename__ = "person"
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    person_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Team(TimestampMixin, Base):
    __tablename__ = "team"
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class TeamMember(TimestampMixin, Base):
    __tablename__ = "team_member"
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id"), nullable=False)
    person_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("person.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="member")
    duplicate_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Project(TimestampMixin, Base):
    __tablename__ = "project"
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    track_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("track.id"), nullable=False)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    demo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # draft | demo_pending | demo_returned | demo_verified | withdrawn
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="demo_pending")


class DemoCheck(TimestampMixin, Base):
    __tablename__ = "demo_check"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)  # pass | fail
    checked_by: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resubmit_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("demo_check.id"), nullable=True)
    resubmit_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ScoreSnapshot(TimestampMixin, Base):
    """一次「已线下确认的成绩表」导入；修正生成新版本，旧版本只读保留。"""
    __tablename__ = "score_snapshot"
    __table_args__ = (UniqueConstraint("event_id", "track_id", "version_no", name="uq_snapshot_version"),)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    track_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("track.id"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    source_file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(64), nullable=False)
    confirmed_by: Mapped[str] = mapped_column(String(64), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="published")
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("score_snapshot.id"), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    award_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    finalist_cutoff: Mapped[int] = mapped_column(Integer, nullable=False, default=6)


class ScoreRow(TimestampMixin, Base):
    __tablename__ = "score_row"
    snapshot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("score_snapshot.id"), nullable=False)
    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_name: Mapped[str] = mapped_column(String(160), nullable=False)
    raw_track: Mapped[str | None] = mapped_column(String(120), nullable=True)
    raw_score: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # matched | mismatched | unknown
    issue: Mapped[str | None] = mapped_column(Text, nullable=True)


class ScoringRound(TimestampMixin, Base):
    __tablename__ = "scoring_round"
    __table_args__ = (UniqueConstraint("event_id", "track_id", "seq", name="uq_round_seq"),)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    track_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("track.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="base")  # base | final
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sealed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    market_bonus_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    market_single_choice: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    bonus_map: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    finalist_cutoff: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    award_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=3)


class ScoringDimension(TimestampMixin, Base):
    __tablename__ = "scoring_dimension"
    __table_args__ = (UniqueConstraint("round_id", "code", name="uq_dimension_code"),)
    round_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scoring_round.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    weight_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    max_score: Mapped[int] = mapped_column(Integer, nullable=False, default=100)


class Assignment(TimestampMixin, Base):
    __tablename__ = "assignment"
    __table_args__ = (UniqueConstraint("round_id", "project_id", "judge_id", name="uq_assignment"),)
    round_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scoring_round.id"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"), nullable=False)
    judge_id: Mapped[str] = mapped_column(String(64), nullable=False)
    judge_name: Mapped[str] = mapped_column(String(80), nullable=False)


class JudgeScore(TimestampMixin, Base):
    __tablename__ = "judge_score"
    __table_args__ = (
        Index(
            "uq_judge_score_valid",
            "round_id", "project_id", "judge_id",
            unique=True,
            postgresql_where=text("valid"),
        ),
    )
    round_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scoring_round.id"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"), nullable=False)
    judge_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    dimension_scores: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    raw_total: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("judge_score.id"), nullable=True)


class MarketVote(TimestampMixin, Base):
    __tablename__ = "market_vote"
    __table_args__ = (Index("ix_market_vote_round_project", "round_id", "project_id"),)
    round_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scoring_round.id"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"), nullable=False)
    voter_key: Mapped[str] = mapped_column(String(64), nullable=False)


class TieRule(TimestampMixin, Base):
    __tablename__ = "tie_rule"
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    round_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scoring_round.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False, default="raw_score_desc")
    rule_version: Mapped[str] = mapped_column(String(64), nullable=False)
    registered_by: Mapped[str] = mapped_column(String(64), nullable=False)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Adjudication(TimestampMixin, Base):
    __tablename__ = "adjudication"
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    round_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scoring_round.id"), nullable=False)
    track_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("track.id"), nullable=False)
    project_ids: Mapped[list] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class DuplicateConfirmation(TimestampMixin, Base):
    __tablename__ = "duplicate_confirmation"
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event.id"), nullable=False)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id"), nullable=False)
    member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("team_member.id"), nullable=True)
    result: Mapped[str] = mapped_column(String(32), nullable=False)  # no_conflict | confirmed_conflict
    checked_by: Mapped[str] = mapped_column(String(64), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLog(TimestampMixin, Base):
    __tablename__ = "audit_log"
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("event.id"), nullable=True)
    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)