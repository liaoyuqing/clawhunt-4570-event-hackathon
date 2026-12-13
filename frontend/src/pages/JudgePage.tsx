import { useCallback, useEffect, useState } from "react";
import { api, errorText, jsonInit } from "../api";
import type { PageProps } from "../App";
import type { Dimension, RoundRow } from "../types";
import { Badge, Card, Empty, ErrorBox } from "../ui";

interface JudgeProject {
  project_id: string;
  project_name: string;
  stage: string;
  my_score: number | null;
  my_dimension_scores: Record<string, number> | null;
  state: "ready" | "incomplete" | "no_judges";
  submitted_count: number;
  judge_count: number;
}

interface JudgeRound {
  round_id: string;
  round_name: string;
  sealed_at: string | null;
  dimensions: Dimension[];
  projects: JudgeProject[];
}

interface RoundSummary {
  id: string;
  name: string;
  kind: string;
  seq: number;
}

export default function JudgePage({ eventId, trackId }: PageProps) {
  const [judgeId, setJudgeId] = useState(() => localStorage.getItem("evt-judge") || "judge-3");
  const [rounds, setRounds] = useState<RoundSummary[]>([]);
  const [roundId, setRoundId] = useState("");
  const [data, setData] = useState<JudgeRound | null>(null);
  const [scores, setScores] = useState<Record<string, Record<string, string>>>({});
  const [comments, setComments] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!eventId) return;
    const query = trackId ? `&track_id=${trackId}` : "";
    api<RoundSummary[]>(`/rounds?event_id=${eventId}${query}`).then((rows) => {
      setRounds(rows);
      setRoundId((current) => current || rows[rows.length - 1]?.id || "");
    }).catch((err) => setError(errorText(err)));
  }, [eventId, trackId]);

  const load = useCallback(() => {
    if (!roundId) return;
    api<JudgeRound>(`/rounds/${roundId}/projects?judge_id=${encodeURIComponent(judgeId)}`)
      .then((round) => {
        setData(round);
        const nextScores: Record<string, Record<string, string>> = {};
        for (const project of round.projects) {
          nextScores[project.project_id] = {};
          for (const dim of round.dimensions) {
            const previous = project.my_dimension_scores?.[dim.code];
            nextScores[project.project_id][dim.code] = previous === undefined ? "" : String(previous);
          }
        }
        setScores(nextScores);
        setError(null);
      })
      .catch((err) => setError(errorText(err)));
  }, [roundId, judgeId]);

  useEffect(load, [load]);

  const submit = async (project: JudgeProject) => {
    if (!data) return;
    const values = scores[project.project_id] ?? {};
    const payload: Record<string, number> = {};
    for (const dim of data.dimensions) {
      const value = Number(values[dim.code]);
      if (values[dim.code] === "" || Number.isNaN(value)) {
        setError(`项目「${project.project_name}」的「${dim.name}」还没打分`);
        return;
      }
      payload[dim.code] = value;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api<{ raw_total: number; version_no: number }>(
        `/rounds/${data.round_id}/scores`,
        {
          ...jsonInit("POST", {
            project_id: project.project_id,
            judge_id: judgeId,
            dimension_scores: payload,
            comment: comments[project.project_id] || null,
          }),
          headers: { "Content-Type": "application/json", "X-Actor-Id": judgeId, "X-Role": "judge" },
        }
      );
      localStorage.setItem("evt-judge", judgeId);
      setNotice(`「${project.project_name}」已提交：合计 ${result.raw_total.toFixed(1)} 分（第 ${result.version_no} 次提交，旧分自动作废）`);
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack phone">
      {notice ? <div className="notice-box">{notice}</div> : null}
      <ErrorBox message={error} />

      <Card title="评委打分" desc="手机竖屏优先；同一项目改分只保留一条有效分，旧分留痕。">
        <div className="grid-2">
          <label className="field">
            评委编号
            <input value={judgeId} onChange={(event) => setJudgeId(event.target.value)} onBlur={() => localStorage.setItem("evt-judge", judgeId)} />
          </label>
          <label className="field">
            评审轮次
            <select value={roundId} onChange={(event) => setRoundId(event.target.value)}>
              {rounds.map((row) => (
                <option key={row.id} value={row.id}>{row.seq}. {row.name}</option>
              ))}
            </select>
          </label>
        </div>
        {data?.sealed_at ? <Badge tone="warn">已封榜，只能查看</Badge> : <Badge tone="ok">评分开放</Badge>}
      </Card>

      {data && data.projects.length === 0 ? <Empty>这个轮次还没有给你分配项目。</Empty> : null}

      {data?.projects.map((project) => (
        <Card
          key={project.project_id}
          title={project.project_name}
          desc={`阶段 ${project.stage} · 已交 ${project.submitted_count}/${project.judge_count} 位评委`}
          actions={project.my_score !== null ? <Badge tone="ok">我的分 {project.my_score.toFixed(1)}</Badge> : <Badge tone="neutral">未提交</Badge>}
        >
          <div className="dim-list">
            {data.dimensions.map((dim) => (
              <label className="dim-row" key={dim.code}>
                <span>
                  {dim.name}
                  <span className="muted small"> · 权重 {(dim.weight_bp / 100).toFixed(0)}%</span>
                </span>
                <input
                  type="number"
                  min={0}
                  max={dim.max_score}
                  step="0.5"
                  disabled={Boolean(data.sealed_at)}
                  value={scores[project.project_id]?.[dim.code] ?? ""}
                  onChange={(event) =>
                    setScores((current) => ({
                      ...current,
                      [project.project_id]: { ...(current[project.project_id] ?? {}), [dim.code]: event.target.value },
                    }))
                  }
                />
              </label>
            ))}
          </div>
          <label className="field">
            评语
            <textarea
              rows={2}
              disabled={Boolean(data.sealed_at)}
              value={comments[project.project_id] ?? ""}
              onChange={(event) => setComments({ ...comments, [project.project_id]: event.target.value })}
            />
          </label>
          <div className="btn-row">
            <button className="btn primary" disabled={busy || Boolean(data.sealed_at)} onClick={() => submit(project)}>
              {project.my_score !== null ? "修改并重新提交" : "提交评分"}
            </button>
            {project.state === "incomplete" ? <span className="muted small">其他评委还没交齐，榜单显示「未齐」</span> : null}
            {project.state === "ready" ? <span className="muted small">本项已齐</span> : null}
          </div>
        </Card>
      ))}
    </div>
  );
}
