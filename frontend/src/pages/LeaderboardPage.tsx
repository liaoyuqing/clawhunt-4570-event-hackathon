import { useCallback, useEffect, useState } from "react";
import { api, errorText, jsonInit } from "../api";
import type { PageProps } from "../App";
import type { Leaderboard } from "../types";
import { Badge, Card, Empty, ErrorBox, score } from "../ui";

interface RoundSummary {
  id: string;
  name: string;
  kind: string;
  seq: number;
}

export default function LeaderboardPage({ eventId, trackId }: PageProps) {
  const [rounds, setRounds] = useState<RoundSummary[]>([]);
  const [roundId, setRoundId] = useState("");
  const [board, setBoard] = useState<Leaderboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [decidedBy, setDecidedBy] = useState("赛事负责人 老陈");
  const [decision, setDecision] = useState("同分按评委原始分高者列前");
  const [ruleForm, setRuleForm] = useState({ name: "终选同分规则", description: "同分先看评委原始分，再看市集票数", type: "raw_score_desc", version: "2026.12-r1" });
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
    api<Leaderboard>(`/rounds/${roundId}/leaderboard`)
      .then((data) => { setBoard(data); setError(null); })
      .catch((err) => setError(errorText(err)));
  }, [roundId]);

  useEffect(load, [load]);

  const resolve = async (adjudicationId: string, projectIds: string[]) => {
    setBusy(true);
    try {
      await api(`/adjudications/${adjudicationId}/resolve`, jsonInit("POST", {
        decided_by: decidedBy,
        decision,
        note: "依据赛前登记的同分裁定规则",
        ordered_project_ids: projectIds,
      }));
      setNotice("裁定已回写，榜单已重算");
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const registerRule = async () => {
    setBusy(true);
    try {
      await api("/tie-rules", jsonInit("POST", {
        event_id: eventId,
        round_id: roundId,
        name: ruleForm.name,
        description: ruleForm.description,
        rule_type: ruleForm.type,
        rule_version: ruleForm.version,
        registered_by: "赛事负责人 老陈",
      }));
      setNotice("同分裁定规则已登记，榜单按规则排序");
      load();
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

      <Card title="榜单" desc="按轮次与赛道出排名；三列分开显示原始分、市集加分与总结果。">
        <div className="grid-2">
          <label className="field">
            轮次
            <select value={roundId} onChange={(event) => setRoundId(event.target.value)}>
              {rounds.map((row) => (
                <option key={row.id} value={row.id}>{row.seq}. {row.name}</option>
              ))}
            </select>
          </label>
          <div className="gate-summary">
            <div className="muted small">成绩快照版本 / 规则版本</div>
            <div>v{board?.score_version ?? "—"} · {board?.rule?.rule_version ?? "未登记规则"}</div>
            <div className="muted small">{board?.rule ? `当前规则：${board.rule.name}（${board.rule.rule_type}）` : "无规则时同分项目只标待裁定，不擅自排序"}</div>
          </div>
        </div>
      </Card>

      {board?.tie_pending ? (
        <div className="warn-box">
          有同分且未登记裁定规则，相关项目已标为「待裁定」；请先登记规则或人工裁定。
        </div>
      ) : null}

      {board ? (
        <Card title={board.round_name} desc={`${board.track_name ?? "本赛道"} · ${board.kind === "final" ? "终选轮（可含市集加分）" : "基础轮（取评委原始分）"}`}>
          {board.rows.length === 0 ? (
            <Empty>还没有可排名的项目。</Empty>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>名次</th>
                    <th>项目</th>
                    <th>原始分</th>
                    <th>加分</th>
                    <th>总结果</th>
                    <th>市集票 / 名次</th>
                    <th>标记</th>
                  </tr>
                </thead>
                <tbody>
                  {board.rows.map((row) => (
                    <tr key={row.project_id} className={board.tie_pending && row.rank !== null && board.rows.filter((r) => r.total === row.total).length > 1 ? "row-warn" : ""}>
                      <td>{row.rank ?? "—"}</td>
                      <td>
                        <div className="strong">{row.project_name}</div>
                        <div className="muted small">{row.state === "ready" ? "评分已齐" : row.state === "incomplete" ? "评分未齐" : "未分配评委"}</div>
                      </td>
                      <td>{score(row.raw_score)}</td>
                      <td>{row.bonus === 0 ? "0" : `+${row.bonus}`}</td>
                      <td className="strong">{score(row.total)}</td>
                      <td>{row.market_votes} / {row.market_rank ?? "—"}</td>
                      <td>
                        {row.award ? <Badge tone="warn">获奖</Badge> : row.qualified ? <Badge tone="info">入围</Badge> : null}
                        {board.tie_pending && row.rank !== null && board.rows.filter((r) => r.total === row.total).length > 1 ? <Badge tone="danger">待裁定</Badge> : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : null}

      {board && board.adjudications.length > 0 ? (
        <Card title="同分裁定" desc="没有规则时不擅自排序，生成待裁定记录；负责人提交后回写顺序并重算。">
          {board.adjudications.map((record) => {
            const names = record.project_ids.map((id) => board.rows.find((row) => row.project_id === id)?.project_name ?? id.slice(0, 8));
            return (
              <div className="resolve-box" key={record.id}>
                <div>
                  同分组：<strong>{names.join(" / ")}</strong>
                  <Badge tone={record.status === "resolved" ? "ok" : "warn"}>{record.status === "resolved" ? "已裁定" : "待裁定"}</Badge>
                </div>
                {record.status !== "resolved" ? (
                  <div className="grid-2">
                    <label className="field">裁定人<input value={decidedBy} onChange={(event) => setDecidedBy(event.target.value)} /></label>
                    <label className="field">结论<input value={decision} onChange={(event) => setDecision(event.target.value)} /></label>
                    <button className="btn primary" disabled={busy} onClick={() => resolve(record.id, record.project_ids)}>按当前顺序提交裁定</button>
                    <button className="btn" disabled={busy} onClick={() => resolve(record.id, [...record.project_ids].reverse())}>反转顺序提交</button>
                  </div>
                ) : (
                  <div className="muted small">{record.decided_by}：{record.decision}</div>
                )}
              </div>
            );
          })}
        </Card>
      ) : null}

      <Card title="登记同分规则" desc="赛前登记；登记后榜单按规则自动排序，不再需要人工裁定。">
        <div className="grid-3">
          <label className="field">规则名称<input value={ruleForm.name} onChange={(event) => setRuleForm({ ...ruleForm, name: event.target.value })} /></label>
          <label className="field">
            规则类型
            <select value={ruleForm.type} onChange={(event) => setRuleForm({ ...ruleForm, type: event.target.value })}>
              <option value="raw_score_desc">原始分高者列前</option>
              <option value="market_votes_desc">市集票数多者列前</option>
              <option value="name_asc">项目名顺序</option>
            </select>
          </label>
          <label className="field">规则版本<input value={ruleForm.version} onChange={(event) => setRuleForm({ ...ruleForm, version: event.target.value })} /></label>
        </div>
        <label className="field">说明<input value={ruleForm.description} onChange={(event) => setRuleForm({ ...ruleForm, description: event.target.value })} /></label>
        <button className="btn" disabled={busy} onClick={registerRule}>登记规则</button>
      </Card>
    </div>
  );
}
