import { useState } from "react";
import { useApi } from "../api.js";
import { Card, PageHead } from "../ui.jsx";
import { AGENTS, FLOWS, Flow, TeamGraph } from "../flow.jsx";

/** Which LLM runs where: shown here and on the Overview. */
export function LlmCard() {
  const [l] = useApi("/llm");
  if (!l) return null;
  return (
    <Card title="Which AI model we use">
      <p style={{ marginTop: 0 }}><b>Ollama</b>, running on this laptop. No API key, no data leaves the machine.</p>
      <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
        {l.models.map((m) => <li key={m.model}><b>{m.model}</b>: {m.used_for}.</li>)}
        <li><b>Groq</b>: used for the single-dataset chatbot (the HDFS live assistant). The 6-system chatbot here runs on Ollama.</li>
      </ul>
    </Card>
  );
}

/** One agent at a time, so the page stays short: buttons pick the agent, then its flowchart and the method. */
function EachAgent() {
  const [i, setI] = useState(0);
  const a = AGENTS[i];
  return (
    <Card title="3. Each agent, one at a time">
      <div className="row" style={{ gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
        {AGENTS.map((x, k) => <button key={x.name} className={k === i ? "btn" : "btn alt"} onClick={() => setI(k)}>{x.name}</button>)}
      </div>
      <p style={{ marginTop: 0 }}><b>{a.name}</b> <span className="small muted">({a.llm === "no LLM" ? "code only, no LLM" : `LLM: ${a.llm}`})</span>: {a.what}</p>
      <Flow steps={a.steps} />
      {a.fallback && <p className="small muted" style={{ marginBottom: 0 }}>{a.fallback}</p>}
      {a.how && <><p className="small" style={{ marginBottom: 4 }}><b>How it works</b></p>
        <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>{a.how.map((h) => <li key={h}>{h}</li>)}</ol></>}
    </Card>
  );
}

export default function How() {
  return (
    <div className="stack">
      <PageHead title="How the agents work">Agents decide, tools compute, code checks. The AI never makes a number.</PageHead>
      <Card title="1. Raw logs to serious alerts"><Flow steps={FLOWS.pipeline} />
        <p className="small muted" style={{ marginBottom: 0 }}>Runs once per system. Each alert keeps the raw lines that triggered it.</p></Card>
      <Card title="2. The agent team (chatbot and alerts)"><TeamGraph />
        <p className="small muted" style={{ marginBottom: 0 }}>Only the supervisor and the writer use the LLM; the four specialist agents follow rules and run code tools, so every number is computed. If the LLM is off or the gate rejects the draft, you still get an answer written by code.</p></Card>
      <EachAgent />
      <LlmCard />
    </div>
  );
}
