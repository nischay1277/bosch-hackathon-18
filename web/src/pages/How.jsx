import { Card, PageHead } from "../ui.jsx";

const STEPS = [
  ["Raw logs", "6 systems: HDFS, BGL, OpenSSH, Proxifier, HealthApp, Windows. Each has its own bundle (parser state, baseline, thresholds, models)."],
  ["Parse", "Drain3 turns every line into an event type. Frozen after the training period, so reruns match."],
  ["Detect", "Detectors per time window or session: new event types, unusual mix, error spikes, isolation forest, and LightGBM where labels exist. Two or more agreeing, or an error spike, = serious."],
  ["Explain", "Each alert keeps its evidence: raw line numbers, top event types, SHAP and a counterfactual."],
];
const TEAM = [
  ["Supervisor", "Reads the question and picks only the specialists it needs. An alert gets all four. Keyword rules if the AI is off."],
  ["Log analysis", "What happened: the alert, its top events against the usual level, new event types, components."],
  ["Correlation", "What is connected: event types that precede and predict others (lag test + lift), order of events, similar past alerts."],
  ["Prediction", "What is next: risk band now, tested metrics where labels exist, what to watch."],
  ["Recommendation", "What to do: runbook search; says 'no action' when nothing fits; leaves out actions a person rejected before."],
  ["Review", "Code checks that every part of the question was covered; one more specialist if not."],
  ["Writer + code gate", "The AI words the findings in three sentences. Code checks every number and its label, and blocks 'caused'. If it fails, the specialists' own text is shown."],
  ["You", "Approve or reject each action. Nothing runs. Decisions are saved and change the next advice."],
];

export default function How() {
  return (
    <div className="stack">
      <PageHead title="How the agents work">Agents decide, tools compute, code gates. The AI never produces a number.</PageHead>
      <Card title="From raw logs to alerts">
        <div className="grid g4">{STEPS.map(([t, x], i) => <div key={t} className="card"><div className="eyebrow">Step {i + 1}</div><b>{t}</b><p className="small">{x}</p></div>)}</div>
      </Card>
      <Card title="The team behind the chat" sub="LangGraph: supervisor, four specialists in parallel, review, writer, code gate, human approval. Memory per chat in SQLite.">
        <div className="grid g4">{TEAM.map(([t, x]) => <div key={t} className="card"><b>{t}</b><p className="small">{x}</p></div>)}</div>
      </Card>
      <Card title="Same backend, two screens">
        <p className="small">This page (React, look from the second team repo) and the Streamlit app call the same Python code: <span className="mono">logpulse/agents/team.py</span> through <span className="mono">logpulse/api/web.py</span>. Runs locally with Ollama; no data leaves the laptop.</p>
      </Card>
    </div>
  );
}
