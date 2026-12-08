import { useEffect, useState } from "react";
import { navigate, readRoute, useApi } from "./api.js";
import Chat from "./pages/Chat.jsx";
import Systems from "./pages/Systems.jsx";
import Alerts from "./pages/Alerts.jsx";
import How from "./pages/How.jsx";
import Milestone3 from "./pages/Milestone3.jsx";
import Overview from "./pages/Overview.jsx";

const NAV = [
  ["systems", "Systems at risk", "/systems"],
  ["alerts", "Serious alerts", "/alerts"],
  ["how", "How the agents work", "/how"],
];
const M3 = [["lines", "0 · 10 real log lines"], ["correlation", "1 · Correlation"], ["prediction", "2 · Prediction"], ["forecasting", "3 · Forecasting"]];

export default function App() {
  const [route, setRoute] = useState(readRoute);
  const [health] = useApi("/health");
  useEffect(() => {
    const on = () => { setRoute(readRoute()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const Page = { overview: Overview, chat: Chat, systems: Systems, alerts: Alerts, how: How, m3: Milestone3 }[route.page];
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
        <div className="nav-label">Milestone 3</div>
        {M3.map(([id, label]) => (
          <button key={id} className={`nav-item ${route.page === "m3" && route.arg === id ? "active" : ""}`} onClick={() => navigate(`/m3/${id}${route.page === "m3" && route.rest.length ? "/" + route.rest.join("/") : ""}`)}>{label}</button>
        ))}
        <button className={`nav-item ${route.page === "chat" ? "active" : ""}`} onClick={() => navigate("/chat")}>4 · Ask the chatbot</button>
        <div className="nav-label">Dashboard</div>
        {NAV.map(([id, label, path]) => (
          <button key={id} className={`nav-item ${route.page === id ? "active" : ""}`} onClick={() => navigate(path)}>{label}</button>
        ))}
        <div className="nav-label">Running on</div>
        <div className="small muted" style={{ padding: "0 10px" }}>
          {health ? <>6 log systems · answers worded by <span className="mono">{health.llm}</span>, every number checked by code</> : "Connecting to the backend…"}
        </div>
      </aside>
      <main className={`main ${route.page === "chat" ? "wide" : ""}`}><Page key={route.page} arg={route.arg} rest={route.rest} /></main>
    </div>
  );
}
