import { useEffect, useState } from "react";
import { api } from "./api";
import type { EventRow, TrackRow } from "./types";
import ProjectsPage from "./pages/ProjectsPage";
import DemoPage from "./pages/DemoPage";
import ImportPage from "./pages/ImportPage";
import SetupPage from "./pages/SetupPage";
import JudgePage from "./pages/JudgePage";
import MarketPage from "./pages/MarketPage";
import LeaderboardPage from "./pages/LeaderboardPage";

const NAV = [
  { path: "/projects", label: "项目与队伍" },
  { path: "/demo", label: "Demo 验证" },
  { path: "/import", label: "成绩与版本" },
  { path: "/setup", label: "评分配置" },
  { path: "/judge", label: "评委打分" },
  { path: "/market", label: "市集投票" },
  { path: "/leaderboard", label: "榜单与裁定" },
];

export interface PageProps {
  eventId: string;
  trackId: string;
  nav: (path: string) => void;
}

function currentRoute(): string {
  const hash = window.location.hash.replace(/^#/, "");
  return hash.split("?")[0] || "/projects";
}

export default function App() {
  const [events, setEvents] = useState<EventRow[]>([]);
  const [tracks, setTracks] = useState<TrackRow[]>([]);
  const [eventId, setEventId] = useState("");
  const [trackId, setTrackId] = useState("");
  const [route, setRoute] = useState(currentRoute);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onHash = () => setRoute(currentRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api<EventRow[]>("/events")
      .then((list) => {
        setEvents(list);
        if (list.length > 0) setEventId((current) => current || list[0].id);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, []);

  useEffect(() => {
    if (!eventId) return;
    api<TrackRow[]>(`/tracks?event_id=${eventId}`)
      .then((list) => {
        setTracks(list);
        setTrackId(list[0]?.id ?? "");
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, [eventId]);

  const nav = (path: string) => {
    window.location.hash = path;
    setRoute(path.split("?")[0]);
  };

  const props: PageProps = { eventId, trackId, nav };

  let page: JSX.Element;
  switch (route) {
    case "/demo":
      page = <DemoPage {...props} />;
      break;
    case "/import":
      page = <ImportPage {...props} />;
      break;
    case "/setup":
      page = <SetupPage {...props} />;
      break;
    case "/judge":
      page = <JudgePage {...props} />;
      break;
    case "/market":
      page = <MarketPage {...props} />;
      break;
    case "/leaderboard":
      page = <LeaderboardPage {...props} />;
      break;
    default:
      page = <ProjectsPage {...props} />;
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">EVT</span>
          <div>
            <strong>线下活动管理系统 · 黑客松评审</strong>
            <div className="muted small">项目与 Demo 验证 · 成绩版本 · 在线评分 · 市集与终选</div>
          </div>
        </div>
        <div className="context">
          <label>
            活动
            <select value={eventId} onChange={(event) => setEventId(event.target.value)}>
              {events.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            赛道
            <select value={trackId} onChange={(event) => setTrackId(event.target.value)}>
              {tracks.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>

      <nav className="tabs">
        {NAV.map((item) => (
          <button key={item.path} className={route === item.path ? "tab active" : "tab"} onClick={() => nav(item.path)}>
            {item.label}
          </button>
        ))}
      </nav>

      {error ? <div className="error-box">{error}</div> : null}
      {!eventId ? <div className="empty">还没有活动数据。请先运行 seed 脚本或通过接口创建活动。</div> : page}

      <footer className="footer muted small">
        EVT-08 赛事板块 · 与 EVT-01 活动开关 / EVT-05 人员 / EVT-09 鉴权审计按接口桩对接
      </footer>
    </div>
  );
}
