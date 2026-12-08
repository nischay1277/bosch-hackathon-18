import { useEffect, useState } from "react";
import { api, askInNewChat, navigate, useApi } from "../api.js";
import { compact, int } from "../format.js";
import { Badge, Card, Kpi, PageHead } from "../ui.jsx";
import { FLOWS, Flow } from "../flow.jsx";

const ORDER = ["openssh", "bgl", "hdfs", "proxifier", "healthapp", "windows"];
const STEPS = [
  ["Systems at risk", "Which of the 6 systems needs attention, and its whole-log history.", "/systems"],
  ["Pick a serious alert", "Alerts the detectors agree on, with raw-line evidence.", "/alerts"],
  ["10 real log lines", "What the logs looked like around the alert.", "/m3/lines"],
  ["Correlation", "Which event precedes and predicts which, with the test behind it.", "/m3/correlation"],
  ["Prediction", "How risky it is now, and how that model was tested.", "/m3/prediction"],
  ["Forecasting", "What to expect next, checked against what really happened.", "/m3/forecasting"],
  ["Ask the chatbot", "Any question; the team answers with evidence; you approve actions.", "/chat"],
];

export default function Overview() {
  const [ex] = useApi("/examples");
  const [health] = useApi("/health");
  const [totals, setTotals] = useState(null);
  useEffect(() => {
    let alive = true, timer;
    const load = (tries) => Promise.all(ORDER.map((s) => api(`/systems/${s}`))).then((rows) => alive && setTotals({
      lines: rows.reduce((a, r) => a + r.lines, 0), high: rows.reduce((a, r) => a + r.high, 0),
      bySys: Object.fromEntries(rows.map((r) => [r.system, r])),
    })).catch(() => { if (alive && tries > 0) timer = setTimeout(() => load(tries - 1), 2000); });   // the backend may still be starting
    load(5);
    return () => { alive = false; clearTimeout(timer); };
  }, []);
  const examples = ex?.examples || {};

  return (
    <div className="stack">
      <PageHead eyebrow="Bosch BGSW AI Hackathon · Milestone 3" title="LogPulse: correlate, predict, recommend, with evidence">
        On-call engineers face millions of log lines across many systems. LogPulse finds the serious moments, links the events that lead to them, says what is likely next, and suggests what to do. Every number is computed by code, and a person approves every action.
      </PageHead>

      <Card title="What we want to show in this milestone">
        <ol style={{ margin: 0, paddingLeft: 20 }}>
          <li><b>Correlation.</b> For a serious alert, which event types come first and predict the others, tested with a lagged statistical test, not guessed.</li>
          <li><b>Prediction.</b> A risk band per system. On BGL, the one system with real failure labels, it is tested on months it never saw.</li>
          <li><b>Forecasting.</b> What to watch for in the next minutes, then checked against what really happened, next to how often it happens anyway.</li>
          <li><b>Recommendation + chatbot.</b> A supervisor and four specialist agents answer any question with evidence; actions wait for a person.</li>
        </ol>
        <p className="small muted" style={{ marginBottom: 0 }}>The milestone question: "show the end-to-end working solution that correlates, predicts and recommends with clear evidence."</p>
      </Card>

      <div className="grid g4">
        <Kpi label="Log systems" value="6" sub="HDFS, BGL, OpenSSH, Proxifier, HealthApp, Windows" />
        <Kpi label="Log lines analysed" value={totals ? compact(totals.lines) : "…"} sub="parsed into event types, frozen after training" />
        <Kpi label="Serious alerts found" value={totals ? int(totals.high) : "…"} sub={totals ? `${int(totals.bySys.hdfs.high)} of them are HDFS blocks (counted per block); ${int(totals.high - totals.bySys.hdfs.high)} on the other 5 systems` : "2+ detectors agree, or an error spike"} />
        <Kpi label="AI model" value={health ? health.llm.replace("ollama:", "") : "…"} sub="local Ollama: no data leaves the laptop" />
      </div>

      <Card title="The architecture in one line" sub="Details and flowcharts for each part on 'How the agents work'.">
        <Flow steps={FLOWS.pipeline} />
        <div className="mt"><Flow steps={FLOWS.team} /></div>
        <div className="row mt"><button className="btn" onClick={() => navigate("/how")}>How the agents work</button></div>
      </Card>

      <Card title="How to follow the demo">
        <div className="grid g4">{STEPS.map(([t, x, path], i) => (
          <button key={t} className="card" style={{ textAlign: "left", cursor: "pointer" }} onClick={() => navigate(path)}>
            <div className="eyebrow">Step {i + 1}</div><b>{t}</b><p className="small" style={{ margin: "4px 0 0" }}>{x}</p>
          </button>
        ))}</div>
      </Card>

      <Card title="Examples to run for the mentor" sub={`One real serious alert per system, picked by python -m logpulse.eval.demo_examples (${ex?.made_at || "…"}): an alert where a link passed the tests, preferring a forecast that came true for an event that is rare otherwise.`}>
        <div className="grid g2">{ORDER.map((s) => {
          const x = examples[s];
          const sys = totals?.bySys?.[s];
          if (!x) return (
            <div key={s} className="card"><b>{sys ? `${sys.name} · ${sys.sub}` : s}</b>
              <p className="small muted">None of the serious alerts we tried here has a link that passed the tests. Worth showing: the agents say "no link" instead of guessing.</p>
              <button className="btn alt" onClick={() => navigate(`/alerts/${s}`)}>Its serious alerts</button></div>
          );
          return (
            <div key={s} className="card">
              <div className="spread"><b>{x.name} · {x.sub}</b><span className="mono small">{x.start}</span></div>
              <p className="small" style={{ margin: "4px 0" }}>{x.plain}</p>
              <p className="small" style={{ margin: "4px 0" }}><Badge kind="warn">correlation</Badge> {x.link}.</p>
              <p className="small" style={{ margin: "4px 0" }}><Badge kind={x.forecast ? "good" : "neutral"}>forecast</Badge> {x.forecast
                ? `watch for ${x.forecast.watch} within ${x.forecast.within_min} min: came true; ${Math.round(x.forecast.base_rate * 100)}% of such windows have it anyway.`
                : s === "hdfs" ? "HDFS is checked per block, no time forecast." : `${x.forecasts_checked} forecast${x.forecasts_checked === 1 ? "" : "s"} checked, none came true in the window.`}</p>
              <div className="row" style={{ flexWrap: "wrap" }}>
                <button className="btn" onClick={() => navigate(`/m3/lines/${s}/${x.anomaly_id}`)}>Run this example</button>
                <button className="btn alt" onClick={() => askInNewChat(`${x.name}: which anomaly is causing this?`, { text: "Which anomaly is causing this?", dataset: s, anomaly_id: x.anomaly_id })}>Ask the chatbot</button>
              </div>
            </div>
          );
        })}</div>
      </Card>

      <Card title="Honest limits">
        <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
          <li>Only HDFS and BGL have real failure labels; on the other 4 systems results come from injected test anomalies and the risk is an untested trend.</li>
          <li>Links are statistical ("precedes and predicts"), not proof of cause.</li>
          <li>Logs are replayed history, not a live feed; the Windows log is its first 2 million lines.</li>
        </ul>
      </Card>
    </div>
  );
}
