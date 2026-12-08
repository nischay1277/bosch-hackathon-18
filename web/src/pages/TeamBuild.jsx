import { Card, PageHead } from "../ui.jsx";
import { Flow } from "../flow.jsx";

// Pavithra's HDFS + OpenStack build (pavithra2870/LogPulse), shown as-is and credited. Figures are her SVGs
// (checked: no scripts or links). Numbers on these pages come from her build, not from our 6-system pipeline.
const SOURCE = "From Pavithra's HDFS + OpenStack build (pavithra2870/LogPulse). Numbers on this page come from that build, not from our 6-system pipeline.";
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

function M1() {
  return (
    <div className="stack">
      <PageHead title="Milestone 1: HDFS + OpenStack (team build)">{SOURCE}</PageHead>
      <Card title="In one line">
        <p style={{ margin: 0 }}><b>The loudest signal is usually the wrong one.</b> The cloud run with failures had zero error lines, and 98% of the storage warnings were a false alarm. So the team looked for what was slow, missing or unusual, and simple rules then caught every failure in the test half.</p>
      </Card>
      <Card title="The two systems">
        <Table head={["", "OpenStack (cloud)", "HDFS (storage)"]} rows={[
          ["Log lines", "207,820", "11,175,629"],
          ["Time covered", "29.5 h, 3 runs (May 2017)", "38.7 h (Nov 2008)"],
          ["Tracked", "2,069 VMs", "575,061 blocks on 203 servers"],
          ["Real failures", "4 VMs", "16,838 blocks (2.9%)"],
          ["Best rule", "a boot step is too slow", "risky event, or missing copies"],
          ["Failures caught", "4 of 4", "6,668 of 6,668 (test half)"],
          ["Alarms that were real", "4 of 5 (80%)", "80%"],
        ]} />
      </Card>
      <Card title="Pipeline"><Fig src="/team/pipeline.svg" alt="Collect, parse, group, measure, detect, check" /></Card>
      <div className="grid-2" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 12 }}>
        <Card title="OpenStack findings">
          <List items={[
            ["One step slows down.", "Creating the disk image and starting the VM: normal 13.1 s, the 4 failed VMs 22.4 to 44.5 s."],
            ["Zero errors in the failure run.", "An error counter would miss every failure."],
            ["The timing rule caught all 4.", "5 alarms, 4 confirmed; the fifth may be an unlabelled failure."],
            ["Silence is a signal.", "After the login service failed, API requests fell from 68 to 0.2 per minute."],
            ["Same failure at 06:25 both days.", "Likely a daily scheduled job."],
            ["Most noise is harmless.", "98% of warnings are one message at the same rate in every run."],
            ["Labels can mislead.", "With 198 labels, detecting nothing scores 90.4% accuracy."],
          ]} />
        </Card>
        <Card title="HDFS findings">
          <List items={[
            ["Four servers stand out.", "2% of the servers, involved in 16% of failures (where to look, not proof of cause)."],
            ["The biggest spike was harmless.", "94% routine deletes; the real problem came in the next 10 minutes."],
            ["The top warning is a false alarm.", "\"Exception while serving\" is in more healthy blocks than failed ones."],
            ["Some blocks fail silently.", "2,950 started writing, then went quiet. No third copy after 199 s = alert."],
            ["Six ways blocks fail.", "Delete errors 30%, write exceptions 20%, writes never finished 18%, …"],
            ["Two rules catch them all.", "Missing copies + risky event: 100% caught, 80.2% of alarms real."],
          ]} />
        </Card>
      </div>
      <Card title="Funnels: from all logs to real failures" sub="OpenStack failures are slow, HDFS failures go missing. One needs a clock, the other needs a checklist.">
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))", gap: 12 }}>
          <Fig src="/team/funnel-openstack.svg" alt="OpenStack funnel" /><Fig src="/team/funnel-hdfs.svg" alt="HDFS funnel" />
        </div>
      </Card>
      <Card title="What both systems teach us">
        <List items={[["Loud does not mean broken.", "The top warning was noise in both."], ["Silence is a signal.", "Missing copies, missing traffic and long gaps found what errors missed."],
          ["Grouping is the key step.", "One line looks fine; the story of one VM or block shows the failure."], ["Accuracy is a trap", "when failures are rare: report precision and recall."]]} />
      </Card>
    </div>
  );
}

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
      <PageHead title="Chatbot workflow (team build)">{SOURCE}</PageHead>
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
      <Card title="Two builds, one team">
        <Table head={["", "This 6-system build", "Team HDFS build"]} rows={[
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

export default function TeamBuild({ arg }) {
  return arg === "chat" ? <ChatFlow /> : <M1 />;
}
