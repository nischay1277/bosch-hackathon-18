import { useEffect, useState } from "react";
import { navigate, readRoute, useApi } from "./api.js";
import Chat from "./pages/Chat.jsx";
import Systems from "./pages/Systems.jsx";
import Alerts from "./pages/Alerts.jsx";
import How from "./pages/How.jsx";
import Milestone3 from "./pages/Milestone3.jsx";
import Overview from "./pages/Overview.jsx";
import TryLines from "./pages/TryLines.jsx";
import Parser from "./pages/Parser.jsx";
import TeamBuild from "./pages/TeamBuild.jsx";
import EvidenceGraph from "./pages/EvidenceGraph.jsx";
import Live from "./pages/Live.jsx";
import Trends from "./pages/Trends.jsx";
import M1 from "./pages/M1.jsx";

const NAV = [
  ["systems", "Systems at risk", "/systems"],
  ["trends", "Trends", "/trends"],
  ["alerts", "Serious alerts", "/alerts"],
  ["parser", "Raw line → alert", "/parser"],
  ["how", "How the agents work", "/how"],
];
const M3 = [["correlation", "1 · Correlation"], ["prediction", "2 · Prediction"], ["forecasting", "3 · Forecasting"]];

export default function App() {
  const [route, setRoute] = useState(readRoute);
  const [health] = useApi("/health");
  useEffect(() => {
    const on = () => { setRoute(readRoute()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const Page = { overview: Overview, live: Live, m1: M1, trends: Trends, try: TryLines, chat: Chat, systems: Systems, alerts: Alerts, how: How, parser: Parser, team: TeamBuild, graph: EvidenceGraph, m3: Milestone3 }[route.page];
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M1 8h3l2-5 4 10 2-5h3" /></svg>
          </div>
          <div className="brand-name">LogPulse</div>
        </div>
        <button className={`nav-item ${route.page === "overview" ? "active" : ""}`} onClick={() => navigate("/overview")}>Overview</button>
        <button className={`nav-item ${route.page === "live" ? "active" : ""}`} onClick={() => navigate("/live")}>Live run: Milestones 1 → 4</button>
        <div className="nav-label">Milestone 1 · Data exploration</div>
        <button className={`nav-item ${route.page === "m1" && route.arg !== "hdfs" ? "active" : ""}`} onClick={() => navigate("/m1/openstack/overview")}>OpenStack dashboard</button>
        <button className={`nav-item ${route.page === "m1" && route.arg === "hdfs" ? "active" : ""}`} onClick={() => navigate("/m1/hdfs/overview")}>HDFS dashboard</button>
        <div className="nav-label">Milestone 3</div>
        <button className={`nav-item ${route.page === "try" ? "active" : ""}`} onClick={() => navigate("/try")}>0 · Try 10 log lines</button>
        {M3.map(([id, label]) => (
          <button key={id} className={`nav-item ${route.page === "m3" && route.arg === id ? "active" : ""}`} onClick={() => navigate(`/m3/${id}`)}>{label}</button>
        ))}
        <button className={`nav-item ${route.page === "graph" ? "active" : ""}`} onClick={() => navigate("/graph")}>4 · Evidence graph</button>
        <div className="nav-label">Milestone 4 · Advisor</div>
        <button className={`nav-item ${route.page === "chat" ? "active" : ""}`} onClick={() => navigate("/chat")}>1 · Ask the advisor (chatbot)</button>
        <button className={`nav-item ${route.page === "team" && route.arg === "chat" ? "active" : ""}`} onClick={() => navigate("/team/chat")}>2 · Detailed chatbot workflow (one dataset)</button>
        <div className="nav-label">Dashboard</div>
        {NAV.map(([id, label, path]) => (
          <button key={id} className={`nav-item ${route.page === id ? "active" : ""}`} onClick={() => navigate(path)}>{label}</button>
        ))}
        <div className="nav-label">Running on</div>
        <div className="small muted" style={{ padding: "0 10px" }}>
          {health ? <>6 log systems · answers worded by <span className="mono">{health.llm}</span>, every number checked by code</> : "Connecting to the backend…"}
        </div>
      </aside>
      <main className={`main ${["chat", "team"].includes(route.page) ? "wide" : ""}`}><Page key={["m3", "team", "m1"].includes(route.page) ? `${route.page}-${route.arg}` : route.page} arg={route.arg} rest={route.rest} /></main>
    </div>
  );
}
