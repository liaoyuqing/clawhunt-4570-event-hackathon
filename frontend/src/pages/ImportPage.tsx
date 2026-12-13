import { useCallback, useEffect, useState } from "react";
import { api, errorText, upload } from "../api";
import type { PageProps } from "../App";
import type { PreviewResult, Snapshot, SnapshotRow } from "../types";
import { Badge, Card, Empty, ErrorBox, formatTime } from "../ui";

const STATUS_LABEL: Record<string, string> = { matched: "已匹配", mismatched: "不一致", unknown: "未找到" };

function statusTone(status: string) {
  if (status === "matched") return "ok" as const;
  if (status === "mismatched") return "warn" as const;
  return "danger" as const;
}

function RowsTable({ rows }: { rows: SnapshotRow[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>行</th>
            <th>文件里的项目</th>
            <th>赛道</th>
            <th>得分</th>
            <th>匹配结果</th>
            <th>Demo</th>
            <th>问题</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.row_no}-${row.name}`} className={row.status !== "matched" ? "row-warn" : ""}>
              <td>{row.row_no}</td>
              <td>{row.name}</td>
              <td className="muted">{row.track}</td>
              <td>{row.score ?? "—"}</td>
              <td><Badge tone={statusTone(row.status)}>{STATUS_LABEL[row.status] ?? row.status}</Badge></td>
              <td>{row.demo_verified ? <Badge tone="ok">已验证</Badge> : <Badge tone="danger">未验证</Badge>}</td>
              <td className="muted small">{row.issue ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function ImportPage({ eventId, trackId }: PageProps) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [committed, setCommitted] = useState<Snapshot | null>(null);
  const [versions, setVersions] = useState<Snapshot[]>([]);
  const [viewing, setViewing] = useState<Snapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [meta, setMeta] = useState({
    rule_version: "2026.12-v1",
    confirmed_by: "赛事运营 小周",
    award_slots: "1",
    finalist_cutoff: "2",
    note: "",
  });

  const loadVersions = useCallback(() => {
    if (!eventId) return;
    const query = trackId ? `&track_id=${trackId}` : "";
    api<Snapshot[]>(`/score-snapshots?event_id=${eventId}${query}`)
      .then(setVersions)
      .catch((err) => setError(errorText(err)));
  }, [eventId, trackId]);

  useEffect(loadVersions, [loadVersions]);

  const form = (withMeta: boolean) => {
    const data = new FormData();
    data.append("event_id", eventId);
    data.append("track_id", trackId);
    if (file) data.append("file", file);
    if (withMeta) {
      data.append("rule_version", meta.rule_version);
      data.append("confirmed_by", meta.confirmed_by);
      data.append("award_slots", meta.award_slots);
      data.append("finalist_cutoff", meta.finalist_cutoff);
      if (meta.note) data.append("note", meta.note);
    }
    return data;
  };

  const doPreview = async () => {
    if (!file) { setError("先选择一个成绩文件"); return; }
    setBusy(true);
    setError(null);
    setCommitted(null);
    try {
      setPreview(await upload<PreviewResult>("/score-imports/preview", form(false)));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const doCommit = async () => {
    if (!file) { setError("先选择一个成绩文件"); return; }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const snapshot = await upload<Snapshot>("/score-imports/commit", form(true));
      setCommitted(snapshot);
      setViewing(snapshot);
      setNotice(`已发布成绩 v${snapshot.version_no}，来源文件 ${snapshot.source_file_name}`);
      loadVersions();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const openVersion = async (id: string) => {
    try {
      setViewing(await api<Snapshot>(`/score-snapshots/${id}`));
    } catch (err) {
      setError(errorText(err));
    }
  };

  const affected = committed?.affected ?? [];

  return (
    <div className="stack">
      {notice ? <div className="notice-box">{notice}</div> : null}
      <ErrorBox message={error} />

      <Card
        title="成绩文件导入"
        desc="先预览：显示匹配、不一致与未找到三类行；确认后发布并生成自增版本快照。"
      >
        <div className="grid-2">
          <label className="field">
            成绩文件（CSV / XLSX）
            <input type="file" accept=".csv,.xlsx" onChange={(event) => { setFile(event.target.files?.[0] ?? null); setPreview(null); }} />
          </label>
          <label className="field">
            规则版本
            <input value={meta.rule_version} onChange={(event) => setMeta({ ...meta, rule_version: event.target.value })} />
          </label>
          <label className="field">
            确认人
            <input value={meta.confirmed_by} onChange={(event) => setMeta({ ...meta, confirmed_by: event.target.value })} />
          </label>
          <label className="field">
            获奖名额 / 入围线
            <div className="inline-inputs">
              <input value={meta.award_slots} onChange={(event) => setMeta({ ...meta, award_slots: event.target.value })} />
              <input value={meta.finalist_cutoff} onChange={(event) => setMeta({ ...meta, finalist_cutoff: event.target.value })} />
            </div>
          </label>
        </div>
        <label className="field">
          备注
          <input value={meta.note} onChange={(event) => setMeta({ ...meta, note: event.target.value })} placeholder="例如：现场评委签字确认版" />
        </label>
        <div className="btn-row">
          <button className="btn" disabled={busy || !file} onClick={doPreview}>预览匹配结果</button>
          <button className="btn primary" disabled={busy || !file} onClick={doCommit}>确认发布成绩</button>
        </div>
        <p className="muted small">同一份文件按 sha256 判重；需要修正时对旧版本点「修正」，会生成新版本并把旧版标为 superseded。</p>
      </Card>

      {preview ? (
        <Card title={`预览：${preview.file_name}`} desc={`共 ${preview.total} 行 · 匹配 ${preview.match_count} · 不一致 ${preview.mismatch_count} · 未找到 ${preview.unknown_count}`}>
          <RowsTable rows={preview.rows} />
        </Card>
      ) : null}

      {committed ? (
        <Card title={`已发布 v${committed.version_no}`} desc={`来源 ${committed.source_file_name} · sha256 ${committed.file_sha256.slice(0, 16)}… · 规则 ${committed.rule_version} · 确认人 ${committed.confirmed_by} · 发布 ${formatTime(committed.published_at)}`}>
          {affected.length === 0 ? (
            <Empty>这是首个版本，没有受影响项目。</Empty>
          ) : (
            <>
              <h3 className="sub-title">受影响的 {affected.length} 个项目（名次 / 获奖 / 入围变化）</h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>项目</th><th>名次</th><th>获奖</th><th>入围</th></tr>
                  </thead>
                  <tbody>
                    {affected.map((item) => {
                      const row = committed.rows.find((r) => r.project_id === item.project_id);
                      return (
                        <tr key={item.project_id} className="row-highlight">
                          <td>{row?.name ?? item.project_id.slice(0, 8)}</td>
                          <td>{item.old_rank ?? "—"} → <strong>{item.new_rank ?? "—"}</strong></td>
                          <td>{item.old_award ? "是" : "否"} → <strong>{item.new_award ? "是" : "否"}</strong></td>
                          <td>{item.old_qualified ? "是" : "否"} → <strong>{item.new_qualified ? "是" : "否"}</strong></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Card>
      ) : null}

      <Card title="成绩版本" desc="旧版本可查看但不能改写；修正会生成新版本。">
        {versions.length === 0 ? (
          <Empty>还没有发布过成绩。</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>版本</th><th>来源文件</th><th>规则版本</th><th>确认人</th><th>发布时间</th><th>状态</th><th /></tr>
              </thead>
              <tbody>
                {versions.map((version) => (
                  <tr key={version.id}>
                    <td>v{version.version_no}</td>
                    <td>{version.source_file_name}</td>
                    <td>{version.rule_version}</td>
                    <td>{version.confirmed_by}</td>
                    <td className="muted small">{formatTime(version.published_at)}</td>
                    <td>
                      <Badge tone={version.status === "published" ? "ok" : "neutral"}>{version.status === "published" ? "当前生效" : "已归档"}</Badge>
                    </td>
                    <td><button className="btn small ghost" onClick={() => openVersion(version.id)}>查看</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {viewing ? (
        <Card title={`成绩明细 v${viewing.version_no}`} desc={`文件 ${viewing.source_file_name} · sha256 ${viewing.file_sha256}`}>
          {viewing.status !== "published" ? <p className="hint-line">旧版本只读，用于追溯当时发布的分数与匹配结果。</p> : null}
          <RowsTable rows={viewing.rows} />
        </Card>
      ) : null}
    </div>
  );
}
