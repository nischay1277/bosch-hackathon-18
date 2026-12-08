import { navigate } from "../api.js";
import { Card, PageHead } from "../ui.jsx";
import { FLOWS, Flow } from "../flow.jsx";
import { LlmCard } from "./How.jsx";

const POINTS = [
  ["Correlation", "which event comes before which, tested, not guessed", "/m3/correlation"],
  ["Prediction", "how risky a system is now, and how well that was tested", "/m3/prediction"],
  ["Forecasting", "what to expect next, checked against what really happened", "/m3/forecasting"],
  ["Recommendation", "what to do, from runbooks; a person approves", "/chat"],
];

export default function Overview() {
  return (
    <div className="stack">
      <PageHead eyebrow="Bosch BGSW AI Hackathon · Milestone 3" title="LogPulse: correlate, predict, recommend">
        6 log systems, millions of lines. LogPulse finds the serious moments, links the events behind them, says what comes next and what to do.
      </PageHead>
      <Card title="Milestone 3 in one picture"><Flow steps={FLOWS.m3} /></Card>
      <div className="grid g4">
        {POINTS.map(([t, x, path]) => (
          <button key={t} className="card" style={{ textAlign: "left", cursor: "pointer" }} onClick={() => navigate(path)}>
            <b>{t}</b><p className="small" style={{ margin: "4px 0 0" }}>{x}</p>
          </button>
        ))}
      </div>
      <div className="row"><button className="btn" onClick={() => navigate("/try")}>Try it: 10 log lines</button><span className="small muted">Pick or paste 10 lines and watch every agent's output.</span></div>
      <LlmCard />
    </div>
  );
}
