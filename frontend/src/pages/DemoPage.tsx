import { useCallback, useEffect, useMemo, useState } from "react";
import { api, errorText, jsonInit } from "../api";
import type { PageProps } from "../App";
import type { DemoCheck, ProjectRow } from "../types";
import { Badge, Card, Empty, ErrorBox, formatTime } from "../ui";

function nowLocal(): string {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`;
}

export default function DemoPage({ eventId, trackId, nav }: PageProps) {
  const [projects, setProjects] = useState<ProjectRow[]>([]);
  const [selected, setSelected] = useState("");
  const [checks, setChecks] = useState<DemoCheck[]>([]);
  const [verified, setVerified] = useState(false);
  const [result, setResult] = useState<"pass" | "fail">("pass");
  const [checkedAt, setCheckedAt] = useState(nowLocal());
  const [checkedBy, setCheckedBy] = useState("赛事负责人 老陈");
  const [note, setNote] = useState("");
  const [due, setDue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadProjects = useCallback(() => {
    if (!eventId) return;
    const query = trackId ? `&track_id=${trackId}` : "";
    api<ProjectRow[]>(`/projects?event_id=${eventId}${query}`).then((rows) => {
      setProjects(rows);
      setSelected((current) => {
        if (current && rows.some((row) => row.id === current)) return current;
        const fromHash = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("project");
        if (fromHash && rows.some((row) => row.id === fromHash)) return fromHash;
        return rows[0]?.id ?? "";
      });
    }).catch((err) => setError(errorText(err)));
  }, [eventId, trackId]);

  useEffect(loadProjects, [loadProjects]);

  const loadChecks = useCallback(() => {
    if (!selected) return;
    api<{ checks: DemoCheck[]; verified: boolean }>(`/projects/${selected}/demo-checks`)
      .then((data) => {
        setChecks(data.checks);
        setVerified(data.verified);
      })
      .catch((err) => setError(errorText(err)));
  }, [selected]);

  useEffect(loadChecks, [loadChecks]);

  const project = useMemo(() => projects.find((row) => row.id === selected), [projects, selected]);

  const submit = async () => {
    if (!selected) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const payload: Record<string, unknown> = {
        checked_at: new Date(checkedAt).toISOString(),
        result,
        checked_by: checkedBy,
        note: note.trim() || null,
      };
      if (result === "fail" && due) payload.resubmit_due_at = new Date(due).toISOString();
      const response = await api<{ stage: string; resubmit_of_id: string | null }>(
        `/projects/${selected}/demo-checks`,
        jsonInit("POST", payload)
      );
      setNotice(
        response.stage === "demo_verified"
          ? "验证通过，项目已进入可评审状态"
          : `已退回补交，截止 ${due || "3 天后"}`
      );
      setNote("");
      setDue("");
      loadProjects();
      loadChecks();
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

      <Card
        title="Demo 验证"
        desc="只有「验证通过」的项目可以进入评审；每次验证追加一行历史，退回后补交会关联原记录。"
        actions={<button className="btn ghost" onClick={() => { loadProjects(); loadChecks(); }}>刷新</button>}
      >
        <div className="grid-2">
          <label className="field">
            选择项目
            <select value={selected} onChange={(event) => setSelected(event.target.value)}>
              {projects.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.name}（{row.team_name}）
                </option>
              ))}
            </select>
          </label>
          <div className="gate-summary">
            <div className="muted small">当前状态</div>
            {verified ? <Badge tone="ok">已验证通过</Badge> : project?.stage === "demo_returned" ? <Badge tone="warn">已退回，待补交</Badge> : <Badge tone="neutral">未验证</Badge>}
            <div className="muted small">累计验证 {checks.length} 次{project?.demo_check_count ? `（列表口径 ${project.demo_check_count} 次）` : ""}</div>
          </div>
        </div>
        {!verified ? (
          <p className="hint-line">此项目调用评分接口会返回 409（demo_not_verified），页面按钮隐藏只是体验优化，闸门在后端。</p>
        ) : null}
      </Card>

      <Card title="录入本次验证" desc="验证时间必须带时区；退回必须写原因，默认 3 天内补交。">
        <div className="grid-3">
          <label className="field">
            结论
            <select value={result} onChange={(event) => setResult(event.target.value as "pass" | "fail")}>
              <option value="pass">通过</option>
              <option value="fail">不通过，退回补交</option>
            </select>
          </label>
          <label className="field">
            实测时间
            <input type="datetime-local" value={checkedAt} onChange={(event) => setCheckedAt(event.target.value)} />
          </label>
          <label className="field">
            实测人
            <input value={checkedBy} onChange={(event) => setCheckedBy(event.target.value)} />
          </label>
        </div>
        {result === "fail" ? (
          <div className="grid-2">
            <label className="field">
              退回原因（必填）
              <textarea rows={2} value={note} onChange={(event) => setNote(event.target.value)} placeholder="例如：演示链接 502，现场无法打开" />
            </label>
            <label className="field">
              补交截止
              <input type="datetime-local" value={due} onChange={(event) => setDue(event.target.value)} />
            </label>
          </div>
        ) : (
          <label className="field">
            备注
            <textarea rows={2} value={note} onChange={(event) => setNote(event.target.value)} placeholder="可填现场演示情况" />
          </label>
        )}
        <button className="btn primary" disabled={busy || !selected} onClick={submit}>
          {busy ? "提交中…" : "提交验证结果"}
        </button>
      </Card>

      <Card title="验证历史" desc="补交通过的新记录会带 resubmit_of_id 指回被退回的那条。">
        {checks.length === 0 ? (
          <Empty>还没有验证记录。</Empty>
        ) : (
          <ol className="timeline">
            {[...checks].reverse().map((check) => (
              <li key={check.id}>
                <div className="timeline-head">
                  <Badge tone={check.result === "pass" ? "ok" : "warn"}>{check.result === "pass" ? "通过" : "退回"}</Badge>
                  <span className="muted small">{formatTime(check.checked_at)} · {check.checked_by}</span>
                </div>
                {check.note ? <p>{check.note}</p> : null}
                {check.resubmit_due_at ? <p className="muted small">补交截止：{formatTime(check.resubmit_due_at)}</p> : null}
                {check.resubmit_of_id ? <p className="muted small">补交自记录 {check.resubmit_of_id.slice(0, 8)}…</p> : null}
              </li>
            ))}
          </ol>
        )}
      </Card>

      <p className="muted small">
        需要回到总览？<button className="link" onClick={() => nav("/projects")}>查看项目与队伍</button>
      </p>
    </div>
  );
}
