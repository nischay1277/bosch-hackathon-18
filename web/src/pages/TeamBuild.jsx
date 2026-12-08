import { Card, PageHead } from "../ui.jsx";
import { Flow } from "../flow.jsx";
import LiveBot from "./LiveBot.jsx";

// Detailed chatbot workflow on one dataset (HDFS replayed live), from the team's one-dataset build.
// The figure is an SVG from that build (checked: no scripts or links).
const Fig = ({ src, alt }) => <img src={src} alt={alt} style={{ width: "100%", height: "auto", display: "block", borderRadius: 6 }} />;
const List = ({ items }) => (
  <ol className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>
    {items.map(([t, d]) => <li key={t}><b>{t}</b> {d}</li>)}
  </ol>
);
const Table = ({ head, rows }) => (
  <table className="small" style={{ width: "100%", borderCollapse: "collapse" }}>
    <thead><tr style={{ textAlign: "left" }}>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((r) => <tr key={r[0]} style={{ borderTop: "1px solid var(--rule)" }}>{r.map((c, i) => <td key={i} style={{ padding: "4px 6px 4px 0" }}>{i ? c : <b>{c}</b>}</td>)}</tr>)}</tbody>
  </table>
);

const FLOW = [
  { who: "data", title: "Log lines arrive", text: "replayed live" },
  { who: "model", title: "Detector", text: "code + CatBoost model" },
  { who: "code", title: "Normal or anomaly?", text: "vs this system's usual rate" },
  { who: "code", title: "Incident", text: "related anomalies grouped" },
  { who: "agent", title: "Supervisor", text: "or your question" },
  [{ who: "agent", title: "Log analysis" }, { who: "agent", title: "Correlation" }, { who: "agent", title: "Prediction" }, { who: "agent", title: "Recommendation" }],
  { who: "code", title: "Checks", text: "numbers, times, servers, wording" },
  { who: "person", title: "You", text: "accept or reject, remembered" },
];

function ChatFlow() {
  return (
    <div className="stack">
      <PageHead title="Detailed chatbot workflow (one dataset)">The full chatbot workflow, end to end, on one dataset (HDFS storage logs replayed live). Numbers on this page come from that one-dataset build.</PageHead>
      <Card title="The whole flow" sub="Code and models find things. The AI chooses who investigates and explains the result."><Flow steps={FLOW} /></Card>
      <Card title="The agent team"><Fig src="/team/agent-team.svg" alt="Supervisor and four agents with their tools" /></Card>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 12 }}>
        <Card title="Who the supervisor sends">
          <Table head={["Trigger", "First", "Then"]} rows={[
            ["New incident", "Log analysis + Correlation + Prediction", "Recommendation"],
            ["Early warning", "Prediction + Recommendation", ""],
            ["Incident grew", "Log analysis + Recommendation", ""],
            ["Your question", "the AI picks (keywords if the AI is off)", "one more agent if a finding is unsure"],
          ]} />
        </Card>
        <Card title="Each agent's loop">
          <List items={[["Think, call tools, read, answer.", "At least one tool call; at most 3 rounds."], ["No peeking.", "Tools only see logs up to the replay clock."],
            ["AI off?", "The agent runs its usual tools and shows their results."], ["Checked.", "Every number, time, server and folder must come from a tool; \"linked\", never \"caused\". One rewrite, then code writes it."]]} />
        </Card>
      </div>
      <Card title="One incident, start to end">
        <List items={[["07:56", "A folder is mass-deleted: early warning, delete errors likely."], ["Seconds later", "\"Delete failed\" passes its limit: incident INC-2."],
          ["Correlation", "Linked to that folder's cleanup, about 70 s earlier; a second folder is rejected as chance."],
          ["Recommendation", "Data risk low (pieces were being deleted anyway): do not restore; delete in smaller batches next time."],
          ["You", "Reject an action: it is saved and held back next time."]]} />
      </Card>
      <Card title="6 systems vs one dataset">
        <Table head={["", "6-system build", "One-dataset workflow"]} rows={[
          ["Systems", "6 (HDFS, BGL, OpenSSH, Proxifier, HealthApp, Windows)", "HDFS live replay (+ OpenStack in Milestone 1)"],
          ["AI model", "Ollama on the laptop (qwen2.5:7b, llama3.2)", "Groq, hosted, with backups"],
          ["Specialists", "rule-based agents running code tools", "LLM agents, think-call-answer loop"],
          ["Prediction", "risk of an alert in the next 60 min (BGL)", "CatBoost: will this block fail?"],
          ["Chat memory", "SQLite, survives a restart", "in memory; decisions saved"],
          ["Shared ideas", "supervisor + 4 specialists, code gate, approvals", "saved decisions, runbooks, link critic, masking"],
        ]} />
      </Card>
    </div>
  );
}

// The live assistant first, then how it works.
export default function TeamBuild() {
  return <div className="stack"><LiveBot /><ChatFlow /></div>;
}
