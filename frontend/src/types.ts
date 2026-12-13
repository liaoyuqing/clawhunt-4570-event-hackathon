export interface EventRow {
  id: string;
  name: string;
  code: string;
}

export interface TrackRow {
  id: string;
  event_id: string;
  name: string;
  code: string;
}

export interface DemoState {
  verified: boolean;
  stage: string;
  checked_at: string | null;
  result: "pass" | "fail" | null;
  checked_by: string | null;
}

export interface Suspect {
  member_id: string;
  member_name: string;
  team_id: string;
  team_name: string;
  other_member_id: string;
  other_member_name: string;
  other_team_id: string;
  other_team_name: string;
  reasons: string[];
}

export interface Member {
  id: string;
  name: string;
  person_id: string | null;
  duplicate_confirmed?: boolean;
}

export interface ProjectRow {
  id: string;
  name: string;
  summary: string | null;
  demo_url: string | null;
  stage: string;
  track_id: string;
  track_name: string | null;
  team_id: string;
  team_name: string | null;
  demo: DemoState;
  demo_check_count: number;
  members: Member[];
  duplicate_warnings: number;
  duplicate_suspects: Suspect[];
}

export interface DemoCheck {
  id: string;
  result: "pass" | "fail";
  checked_at: string;
  checked_by: string;
  note: string | null;
  resubmit_of_id: string | null;
  resubmit_due_at: string | null;
}

export interface RoundRow {
  id: string;
  name: string;
  kind: "base" | "final";
  seq: number;
  sealed_at: string | null;
  sealed_by: string | null;
  market_bonus_enabled: boolean;
  bonus_map: Record<string, number>;
  finalist_cutoff: number;
  award_slots: number;
  weight_sum: number;
  dimensions: Dimension[];
  assignments: Assignment[];
  projects: RoundProject[];
}

export interface Dimension {
  id?: string;
  code: string;
  name: string;
  weight_bp: number;
  max_score: number;
}

export interface Assignment {
  id: string;
  project_id: string;
  judge_id: string;
  judge_name: string;
}

export interface RoundProject {
  id: string;
  name: string;
  stage: string;
  state: "ready" | "incomplete" | "no_judges";
  raw_score: number | null;
  bonus: number;
  total: number | null;
  market_rank: number | null;
  market_votes: number;
}

export interface LeaderboardRow {
  project_id: string;
  project_name: string;
  team_id: string;
  stage: string;
  state: string;
  raw_score: number | null;
  bonus: number;
  total: number | null;
  market_rank: number | null;
  market_votes: number;
  rank: number | null;
  qualified: boolean;
  award: boolean;
}

export interface Adjudication {
  id: string;
  status: string;
  project_ids: string[];
  decided_by: string | null;
  decision: string | null;
}

export interface Leaderboard {
  round_id: string;
  round_name: string;
  kind: string;
  track_id: string;
  track_name: string | null;
  score_version: number | null;
  rule: { id: string; name: string; rule_type: string; rule_version: string } | null;
  tie_pending: boolean;
  adjudications: Adjudication[];
  rows: LeaderboardRow[];
}

export interface MarketItem {
  project_id: string;
  project_name: string;
  votes: number;
  rank: number;
  bonus: number;
}

export interface MarketResults {
  round_id: string;
  round_name: string;
  single_choice: boolean;
  bonus_enabled: boolean;
  bonus_map: Record<string, number>;
  results: MarketItem[];
}

export interface SnapshotRow {
  row_no: number;
  name: string;
  track: string;
  score: number | null;
  status: "matched" | "mismatched" | "unknown";
  issue: string | null;
  project_id: string | null;
  demo_verified: boolean;
  demo: DemoState | null;
}

export interface Affected {
  project_id: string;
  old_rank: number | null;
  new_rank: number | null;
  old_award: boolean;
  new_award: boolean;
  old_qualified: boolean;
  new_qualified: boolean;
}

export interface Snapshot {
  id: string;
  version_no: number;
  track_id: string;
  track_name: string | null;
  source_file_name: string;
  file_sha256: string;
  rule_version: string;
  confirmed_by: string;
  published_at: string;
  status: string;
  supersedes_id: string | null;
  note: string | null;
  award_slots: number;
  finalist_cutoff: number;
  rows: SnapshotRow[];
  affected?: Affected[];
  mismatched?: SnapshotRow[];
}

export interface PreviewResult {
  file_name: string;
  total: number;
  match_count: number;
  mismatch_count: number;
  unknown_count: number;
  rows: SnapshotRow[];
}
export interface TeamResult {
  id: string;
  name: string;
  warnings: string[];
  members: Member[];
  duplicate_suspects: Suspect[];
}
