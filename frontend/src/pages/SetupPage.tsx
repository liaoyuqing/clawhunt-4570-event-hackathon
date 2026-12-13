import { useCallback, useEffect, useState } from "react";
import { api, errorText, jsonInit } from "../api";
import type { PageProps } from "../App";
import type { Assignment, Dimension, ProjectRow, RoundRow } from "../types";
import { Badge, Card, Empty, ErrorBox, formatTime } from "../ui";

interface RoundSummary {
  id: string;
  name: string;
  kind: "base" | "final";
  seq: number;
  sealed_at: string | null;
  weight_sum: number;
  dimension_count: number;
  market_bonus_enabled: boolean;
  bonus_map: Record<string, number>;
  finalist_cutoff: number;
  award_slots: number;
}

interface DimDraft {
  code: string;
  name: string;
  percent: string;
  maxScore: string;
}

export default function SetupPage({ eventId, trackId }: PageProps) {
  const [rounds, setRounds] = useState<RoundSummary[]>([]);
  const [roundId, setRoundId] = useState("");
  const [detail, setDetail] = useState<RoundRow | null>(null);
  const [dims, setDims] = useState<DimDraft[]>([]);
  const [projects, setProjects] = useState<ProjectRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [newRound, setNewRound] = useState({ name: "终选评审", kind: "final", seq: "2", award_slots: "1", finalist_cutoff: "2" });
  const [assignForm, setAssignForm] = useState({ project_id: "", judge_id: "judge-3", judge_name: "评委 王老师" });
  const [bonus, setBonus] = useState({ enabled: false, first: "0", second: "3", third: "" });
  const [busy, setBusy] = useState(false);

  const loadRounds = useCallback(() => {
    if (!eventId) return;
    const query = trackId ? `&track_id=${trackId}` : "";
    api<RoundSummary[]>(`/rounds?event_id=${eventId}${query}`)
      .then((rows) => {
        setRounds(rows);
        setRoundId((current) => current || rows[rows.length - 1]?.id || "");
      })
      .catch((err) => setError(errorText(err)));
  }, [eventId, trackId]);

  useEffect(loadRounds, [loadRounds]);

  useEffect(() => {
    if (!eventId) return;
    const query = trackId ? `&track_id=${trackId}` : "";
    api<ProjectRow[]>(`/projects?event_id=${eventId}${query}`)
      .then((rows) => {
        setProjects(rows);
        setAssignForm((current) => ({ ...current, project_id: current.project_id || rows[0]?.id || "" }));
      })
      .catch((err) => setError(errorText(err)));
  }, [eventId, trackId]);

  const loadDetail = useCallback(() => {
    if (!roundId) return;
    api<RoundRow>(`/rounds/${roundId}`)
      .then((round) => {
        setDetail(round);
        setDims(round.dimensions.map((d) => ({ code: d.code, name: d.name, percent: (d.weight_bp / 100).toFixed(2), maxScore: String(d.max_score) })));
        setBonus({
          enabled: round.market_bonus_enabled,
          first: String(round.bonus_map["1"] ?? 0),
          second: String(round.bonus_map["2"] ?? ""),
          third: String(round.bonus_map["3"] ?? ""),
        });
      })
      .catch((err) => setError(errorText(err)));
  }, [roundId]);

  useEffect(loadDetail, [loadDetail]);

  const weightSum = dims.reduce((sum, dim) => sum + (Number(dim.percent) || 0) * 100, 0);

  const saveDims = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api(`/rounds/${roundId}/dimensions`, jsonInit("PUT", {
        dimensions: dims.map((dim) => ({
          code: dim.code,
          name: dim.name,
          weight_bp: Math.round((Number(dim.percent) || 0) * 100),
          max_score: Number(dim.maxScore) || 100,
        })),
      }));
      setNotice("维度权重已保存");
      loadDetail();
      loadRounds();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const addAssignment = async () => {
    if (!assignForm.project_id || !assignForm.judge_id.trim()) {
      setError("选择项目并填写评委编号");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const assignments: Assignment[] = [...(detail?.assignments ?? []), { id: "", project_id: assignForm.project_id, judge_id: assignForm.judge_id, judge_name: assignForm.judge_name }];
      await api(`/rounds/${roundId}/assignments`, jsonInit("PUT", {
        assignments: assignments.map((item) => ({ project_id: item.project_id, judge_id: item.judge_id, judge_name: item.judge_name })),
      }));
      setNotice(`已分配 ${assignForm.judge_name}`);
      loadDetail();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const saveBonus = async () => {
    setBusy(true);
    setError(null);
    try {
      const map: Record<string, number> = { "1": Number(bonus.first) || 0 };
      if (bonus.second !== "") map["2"] = Number(bonus.second) || 0;
      if (bonus.third !== "") map["3"] = Number(bonus.third) || 0;
      await api(`/rounds/${roundId}`, jsonInit("PATCH", { market_bonus_enabled: bonus.enabled, bonus_map: map }));
      setNotice("终选加分规则已保存");
      loadDetail();
      loadRounds();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const seal = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/rounds/${roundId}/seal`, jsonInit("POST", { sealed_by: "赛事负责人 老陈" }));
      setNotice("本轮已封榜，评分只读");
      loadDetail();
      loadRounds();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const createRound = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await api<{ id: string }>("/rounds", jsonInit("POST", {
        event_id: eventId,
        track_id: trackId,
        name: newRound.name,
        kind: newRound.kind,
        seq: Number(newRound.seq) || 1,
        award_slots: Number(newRound.award_slots) || 1,
        finalist_cutoff: Number(newRound.finalist_cutoff) || 2,
      }));
      setNotice(`已创建轮次「${newRound.name}」`);
      loadRounds();
      setRoundId(created.id);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      {notice ? <div className="notice-box">{notice}</div> : null}
      <ErrorBox message={error} />

      <Card title="评审轮次" desc="基础轮直接取评委原始分；终选轮可叠加市集加分。">
        <div className="grid-2">
          <label className="field">
            选择轮次
            <select value={roundId} onChange={(event) => setRoundId(event.target.value)}>
              {rounds.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.seq}. {row.name}（{row.kind === "final" ? "终选" : "基础"}，权重和 {row.weight_sum / 100}%）
                </option>
              ))}
            </select>
          </label>
          {detail ? (
            <div className="gate-summary">
              <div className="muted small">状态</div>
              {detail.sealed_at ? <Badge tone="warn">已封榜 {formatTime(detail.sealed_at)}</Badge> : <Badge tone="ok">评分中</Badge>}
              <div className="muted small">权重和 {detail.weight_sum / 100}% · 维度 {detail.dimensions.length} 个 · 分配 {detail.assignments.length} 条</div>
            </div>
          ) : null}
        </div>
      </Card>

      {detail ? (
        <>
          <Card
            title="评分维度与权重"
            desc="权重按万分位保存，合计必须等于 100%，否则后端返回 422 并回显当前合计。"
            actions={<button className="btn primary" disabled={busy} onClick={saveDims}>保存权重</button>}
          >
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>编码</th><th>名称</th><th>权重（%）</th><th>满分</th><th /></tr>
                </thead>
                <tbody>
                  {dims.map((dim, index) => (
                    <tr key={index}>
                      <td><input value={dim.code} onChange={(event) => setDims(dims.map((d, i) => (i === index ? { ...d, code: event.target.value } : d)))} /></td>
                      <td><input value={dim.name} onChange={(event) => setDims(dims.map((d, i) => (i === index ? { ...d, name: event.target.value } : d)))} /></td>
                      <td><input type="number" step="0.01" value={dim.percent} onChange={(event) => setDims(dims.map((d, i) => (i === index ? { ...d, percent: event.target.value } : d)))} /></td>
                      <td><input type="number" value={dim.maxScore} onChange={(event) => setDims(dims.map((d, i) => (i === index ? { ...d, maxScore: event.target.value } : d)))} /></td>
                      <td><button className="btn small ghost" onClick={() => setDims(dims.filter((_, i) => i !== index))}>删除</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="btn-row">
              <button className="btn ghost" onClick={() => setDims([...dims, { code: "", name: "", percent: "0", maxScore: "100" }])}>添加维度</button>
              <span className={Math.round(weightSum) === 10000 ? "sum ok" : "sum bad"}>合计 {weightSum / 100}%</span>
            </div>
          </Card>

          <Card title="评委分配" desc="未通过 Demo 验证的项目不能分配，接口返回 409。">
            <div className="grid-3">
              <label className="field">
                项目
                <select value={assignForm.project_id} onChange={(event) => setAssignForm({ ...assignForm, project_id: event.target.value })}>
                  {projects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}{project.demo.verified ? "" : "（Demo 未通过）"}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                评委编号
                <input value={assignForm.judge_id} onChange={(event) => setAssignForm({ ...assignForm, judge_id: event.target.value })} />
              </label>
              <label className="field">
                评委姓名
                <input value={assignForm.judge_name} onChange={(event) => setAssignForm({ ...assignForm, judge_name: event.target.value })} />
              </label>
            </div>
            <button className="btn" disabled={busy} onClick={addAssignment}>添加分配</button>
            {detail.assignments.length === 0 ? (
              <Empty>还没有分配评委。</Empty>
            ) : (
              <ul className="assignment-list">
                {detail.assignments.map((item) => (
                  <li key={item.id || `${item.project_id}-${item.judge_id}`}>
                    {detail.projects.find((p) => p.id === item.project_id)?.name ?? item.project_id.slice(0, 8)} · {item.judge_name}（{item.judge_id}）
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {detail.kind === "final" ? (
            <Card title="市集加分" desc="票数、名次、加分三列分开；未启用的轮次加分为 0。">
              <label className="checkbox">
                <input type="checkbox" checked={bonus.enabled} onChange={(event) => setBonus({ ...bonus, enabled: event.target.checked })} />
                启用市集加分
              </label>
              <div className="grid-3">
                <label className="field">第 1 名加分<input type="number" value={bonus.first} onChange={(event) => setBonus({ ...bonus, first: event.target.value })} /></label>
                <label className="field">第 2 名加分<input type="number" value={bonus.second} onChange={(event) => setBonus({ ...bonus, second: event.target.value })} /></label>
                <label className="field">第 3 名加分<input type="number" value={bonus.third} onChange={(event) => setBonus({ ...bonus, third: event.target.value })} /></label>
              </div>
              <button className="btn primary" disabled={busy} onClick={saveBonus}>保存加分规则</button>
            </Card>
          ) : null}

          <Card title="封榜" desc="封榜后评委不能再改分，读他人评分才放开。">
            {detail.sealed_at ? (
              <p>已由 {detail.sealed_by ?? "负责人"} 于 {formatTime(detail.sealed_at)} 封榜。</p>
            ) : (
              <button className="btn danger" disabled={busy} onClick={seal}>封榜（不可撤销）</button>
            )}
          </Card>
        </>
      ) : (
        <Empty>本赛道还没有轮次，先创建一个。</Empty>
      )}

      <Card title="新建评审轮次">
        <div className="grid-3">
          <label className="field">名称<input value={newRound.name} onChange={(event) => setNewRound({ ...newRound, name: event.target.value })} /></label>
          <label className="field">
            类型
            <select value={newRound.kind} onChange={(event) => setNewRound({ ...newRound, kind: event.target.value })}>
              <option value="base">基础评审</option>
              <option value="final">终选评审</option>
            </select>
          </label>
          <label className="field">顺序<input type="number" value={newRound.seq} onChange={(event) => setNewRound({ ...newRound, seq: event.target.value })} /></label>
        </div>
        <button className="btn" disabled={busy} onClick={createRound}>创建轮次</button>
      </Card>
    </div>
  );
}
