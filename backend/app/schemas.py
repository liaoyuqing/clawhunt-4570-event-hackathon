"""请求体模型（Pydantic v2）。响应统一用 dict，字段名与前端契约一致。"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class EventCreate(BaseModel):
    name: str
    code: str
    timezone: str = "Asia/Shanghai"
    hackathon_enabled: bool = True
    event_type: str = "hackathon"


class TrackCreate(BaseModel):
    event_id: UUID
    name: str
    code: str
    sort_order: int = 0


class MemberCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    person_id: UUID | None = None
    role: str = "member"


class TeamCreate(BaseModel):
    event_id: UUID
    name: str = Field(min_length=1, max_length=120)
    code: str | None = None
    members: list[MemberCreate] = []


class ProjectCreate(BaseModel):
    event_id: UUID
    track_id: UUID
    team_id: UUID
    name: str = Field(min_length=1, max_length=160)
    summary: str | None = None
    demo_url: str | None = None


class DemoCheckCreate(BaseModel):
    checked_at: datetime | None = None
    result: Literal["pass", "fail"]
    checked_by: str
    note: str | None = None
    resubmit_due_at: datetime | None = None


class DuplicateConfirm(BaseModel):
    result: Literal["no_conflict", "confirmed_conflict"]
    checked_by: str
    note: str | None = None


class ImportCommitMeta(BaseModel):
    rule_version: str
    confirmed_by: str
    published_at: datetime | None = None
    note: str | None = None
    award_slots: int = 3
    finalist_cutoff: int = 6


class RoundCreate(BaseModel):
    event_id: UUID
    track_id: UUID
    name: str
    kind: Literal["base", "final"] = "base"
    seq: int = 1
    finalist_cutoff: int = 6
    award_slots: int = 3


class DimensionIn(BaseModel):
    code: str
    name: str
    weight_bp: int = Field(ge=0, le=10000)
    max_score: int = 100


class DimensionsPut(BaseModel):
    dimensions: list[DimensionIn]


class AssignmentIn(BaseModel):
    project_id: UUID
    judge_id: str
    judge_name: str


class AssignmentsPut(BaseModel):
    assignments: list[AssignmentIn]


class ScoreSubmit(BaseModel):
    project_id: UUID
    judge_id: str | None = None
    judge_name: str | None = None
    dimension_scores: dict[str, float]
    comment: str | None = None


class MarketVoteIn(BaseModel):
    project_id: UUID
    voter_key: str


class BonusConfigIn(BaseModel):
    market_bonus_enabled: bool | None = None
    market_single_choice: bool | None = None
    bonus_map: dict[str, float] | None = None
    finalist_cutoff: int | None = None
    award_slots: int | None = None


class SealIn(BaseModel):
    sealed_by: str


class TieRuleIn(BaseModel):
    event_id: UUID
    round_id: UUID | None = None
    name: str
    description: str
    rule_type: Literal["raw_score_desc", "market_votes_desc", "name_asc"] = "raw_score_desc"
    rule_version: str
    registered_by: str


class AdjudicationResolveIn(BaseModel):
    decided_by: str
    decision: str
    note: str | None = None
    ordered_project_ids: list[str] | None = None