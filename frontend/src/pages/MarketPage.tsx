import { useCallback, useEffect, useState } from "react";
import { api, errorText, jsonInit } from "../api";
import type { PageProps } from "../App";
import type { MarketResults } from "../types";
import { Badge, Card, Empty, ErrorBox } from "../ui";

interface RoundSummary {
  id: string;
  name: string;
  kind: string;
  seq: number;
}

function voterKey(): string {
  const existing = localStorage.getItem("evt-voter");
  if (existing) return existing;
  const key = `观众-${Math.random().toString(36).slice(2, 8)}`;
  localStorage.setItem("evt-voter", key);
  return key;
}

export default function MarketPage({ eventId, trackId }: PageProps) {
  const [rounds, setRounds] = useState<RoundSummary[]>([]);
  const [roundId, setRoundId] = useState("");
  const [data, setData] = useState<MarketResults | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [voter] = useState(voterKey);

  useEffect(() => {
    if (!eventId) return;
    const query = trackId ? `&track_id=${trackId}` : "";
    api<RoundSummary[]>(`/rounds?event_id=${eventId}${query}`).then((rows) => {
      setRounds(rows);
      const finals = rows.filter((row) => row.kind === "final");
      setRoundId((current) => current || (finals[finals.length - 1] ?? rows[rows.length - 1])?.id || "");
    }).catch((err) => setError(errorText(err)));
  }, [eventId, trackId]);

  const load = useCallback(() => {
    if (!roundId) return;
    api<MarketResults>(`/rounds/${roundId}/market-results`)
      .then(setData)
      .catch((err) => setError(errorText(err)));
  }, [roundId]);

  useEffect(load, [load]);

  const vote = async (projectId: string) => {
    setBusy(true);
    setError(null);
    try {
      await api(`/rounds/${roundId}/market-votes`, jsonInit("POST", { project_id: projectId, voter_key: voter }));
      setNotice("投票已记录，票数与名次实时更新");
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

      <Card title="市集投票" desc="现场观众为喜欢的项目投票；票数、名次、加分三列分开，加分只在启用加分的终选轮生效。">
        <label className="field">
          轮次
          <select value={roundId} onChange={(event) => setRoundId(event.target.value)}>
            {rounds.map((row) => (
              <option key={row.id} value={row.id}>{row.seq}. {row.name}</option>
            ))}
          </select>
        </label>
        <div className="muted small">我的投票标识：{voter}（同一浏览器只算一票）</div>
        {data ? <div className="muted small">{data.single_choice ? "单选模式：改投会替换上一票" : "多选模式：可给多个项目投票"}</div> : null}
      </Card>

      {data && data.results.length === 0 ? <Empty>本赛道还没有项目。</Empty> : null}

      <div className="market-grid">
        {data?.results.map((item) => (
          <article className="market-card" key={item.project_id}>
            <div className="market-head">
              <h3>{item.project_name}</h3>
              <Badge tone={item.rank === 1 ? "warn" : "neutral"}>第 {item.rank} 名</Badge>
            </div>
            <div className="market-stats">
              <div><span className="stat-value">{item.votes}</span><span className="muted small">票数</span></div>
              <div><span className="stat-value">{item.rank}</span><span className="muted small">市集名次</span></div>
              <div><span className="stat-value">{item.bonus}</span><span className="muted small">加分</span></div>
            </div>
            <button className="btn primary block" disabled={busy} onClick={() => vote(item.project_id)}>投这个项目</button>
          </article>
        ))}
      </div>
    </div>
  );
}
