import { useCallback, useEffect, useState } from "react";
import { ApiError, api, errorText, jsonInit } from "../api";
import type { PageProps } from "../App";
import type { ProjectRow, Suspect, TeamResult } from "../types";
import { Badge, Card, Empty, ErrorBox } from "../ui";

export default function ProjectsPage({ eventId, trackId, nav }: PageProps) {
  const [projects, setProjects] = useState<ProjectRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [teamName, setTeamName] = useState("");
  const [projectName, setProjectName] = useState("");
  const [members, setMembers] = useState("");
  const [creating, setCreating] = useState(false);

  const load = useCallback(() => {
    if (!eventId) return;
    const query = trackId ? `&track_id=${trackId}` : "";
    api<ProjectRow[]>(`/projects?event_id=${eventId}${query}`)
      .then((rows) => {
        setProjects(rows);
        setError(null);
      })
      .catch((err) => setError(errorText(err)));
  }, [eventId, trackId]);

  useEffect(load, [load]);

  const create = async () => {
    if (!teamName.trim() || !projectName.trim()) {
      setError("队伍名与项目名都不能为空");
      return;
    }
    setCreating(true);
    setError(null);
    try {
      const memberNames = members
        .split(/[，,、\s]+/)
        .map((name) => name.trim())
        .filter(Boolean);
      const team = await api<TeamResult>("/teams", jsonInit("POST", {
        event_id: eventId,
        name: teamName.trim(),
        members: memberNames.map((name) => ({ name })),
      }));
      await api("/projects", jsonInit("POST", {
        event_id: eventId,
        track_id: trackId,
        team_id: team.id,
        name: projectName.trim(),
      }));
      setNotice(team.warnings.length > 0 ? team.warnings.join("；") : "项目已创建，等待 Demo 验证");
      setTeamName("");
      setProjectName("");
      setMembers("");
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setCreating(false);
    }
  };

  const confirm = async (suspect: Suspect) => {
    setError(null);
    try {
      await api(`/members/${suspect.member_id}/confirm-duplicate`, jsonInit("POST", {
        result: "no_conflict",
        checked_by: "赛事运营 小周",
        note: "页面核对：同一队员在两支队均有报名记录，已确认无冲突",
      }));
      setNotice(`已记录「${suspect.member_name}」的核对结果`);
      load();
    } catch (err) {
      setError(errorText(err));
    }
  };

  const warnCount = projects.reduce((sum, project) => sum + project.duplicate_warnings, 0);
  const suspects = projects.flatMap((project) => project.duplicate_suspects);

  return (
    <div className="stack">
      {notice ? <div className="notice-box">{notice}</div> : null}
      <ErrorBox message={error} />

      <Card
        title="报名项目"
        desc="队伍、队员与项目报名；同名或同一人员跨队时只提示、不拦保存。"
        actions={<button className="btn ghost" onClick={load}>刷新</button>}
      >
        {projects.length === 0 ? (
          <Empty>本赛道还没有项目，先在下方创建。</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>项目</th>
                  <th>队伍 / 队员</th>
                  <th>Demo 状态</th>
                  <th>同名提示</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {projects.map((project) => (
                  <tr key={project.id}>
                    <td>
                      <div className="strong">{project.name}</div>
                      <div className="muted small">阶段：{project.stage}</div>
                    </td>
                    <td>
                      <div>{project.team_name ?? "—"}</div>
                      <div className="muted small">{project.members.map((m) => m.name).join("、") || "无队员"}</div>
                    </td>
                    <td>
                      {project.demo.verified ? (
                        <Badge tone="ok">已验证通过</Badge>
                      ) : project.demo.stage === "demo_returned" ? (
                        <Badge tone="warn">退回补交</Badge>
                      ) : (
                        <Badge tone="neutral">待验证</Badge>
                      )}
                      <div className="muted small">
                        {project.demo.result === "fail" ? "最近一次未通过" : project.demo.checked_at ? `最近验证 ${project.demo.checked_at.slice(0, 10)}` : "还没有验证记录"}
                      </div>
                    </td>
                    <td>
                      {project.duplicate_warnings > 0 ? (
                        <Badge tone="warn">{project.duplicate_warnings} 条待核对</Badge>
                      ) : (
                        <Badge tone="ok">无</Badge>
                      )}
                      <div className="muted small">共 {project.demo_check_count} 次验证</div>
                    </td>
                    <td>
                      <button className="btn small" onClick={() => nav(`/demo?project=${project.id}`)}>
                        去验证
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {warnCount > 0 ? (
        <Card title="队员同名核对" desc="命中不拦截保存，核对后写一条记录（含核对人与时间）。">
          <ul className="suspect-list">
            {suspects.map((suspect, index) => (
              <li key={`${suspect.member_id}-${suspect.other_member_id}-${index}`}>
                <div>
                  <strong>{suspect.member_name}</strong>（{suspect.team_name}） 与 <strong>{suspect.other_member_name}</strong>
                  （{suspect.other_team_name}）疑似重复
                  <span className="muted small"> · {suspect.reasons.map((r) => (r === "same_name" ? "同名" : "同一人员编号")).join("、")}</span>
                </div>
                <button className="btn small ghost" onClick={() => confirm(suspect)}>
                  确认无冲突
                </button>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <Card title="新建报名项目" desc="创建队伍与项目；队员用逗号、空格或顿号分隔。">
        <div className="grid-3">
          <label className="field">
            队伍名称
            <input value={teamName} onChange={(event) => setTeamName(event.target.value)} placeholder="例如 北斗队" />
          </label>
          <label className="field">
            项目名称
            <input value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder="例如 星图助手" />
          </label>
          <label className="field">
            队员姓名
            <input value={members} onChange={(event) => setMembers(event.target.value)} placeholder="李雷、韩梅梅" />
          </label>
        </div>
        <button className="btn primary" disabled={creating} onClick={create}>
          {creating ? "创建中…" : "创建队伍与项目"}
        </button>
        <p className="muted small">创建后项目处于「待验证」阶段，需要先通过 Demo 验证才能进入评审。</p>
      </Card>
    </div>
  );
}
