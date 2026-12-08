import { useState } from "react";
import { api } from "../api.js";
import { Badge, Card, PageHead } from "../ui.jsx";
import { Flow } from "../flow.jsx";

const SYS = [["openssh", "OpenSSH"], ["bgl", "BGL"], ["hdfs", "HDFS"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];
const VERDICT = { anomaly: "fail", "worth a look": "warn", normal: "good" };
const DET = { D1: "new event type", D2: "mix of event types unlike normal", D3: "sudden volume spike", D5: "isolation forest (unusual counts)", LGBM: "supervised model" };
const STEPS = [
  { who: "data", title: "Raw line" },
  { who: "code", title: "Split header", text: "time, component, level, message" },
  { who: "code", title: "Mask", text: "numbers, IPs → <NUM>, <IP>" },
  { who: "code", title: "Drain3", text: "match a learned event type; unknown = NEW" },
  { who: "code", title: "Group", text: "time windows or sessions" },
  { who: "model", title: "Detectors vote", text: "2 or more agree → High" },
  { who: "agent", title: "Log analysis", text: "normal, worth a look, or anomaly" },
];
const mono = { fontFamily: "var(--mono)", fontSize: 12, wordBreak: "break-all" };

function Stage({ n, label, children }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "28px 150px 1fr", gap: 8, alignItems: "start", padding: "6px 0", borderTop: "1px solid var(--rule)" }}>
      <b className="small muted">{n}</b><b className="small">{label}</b><div>{children}</div>
    </div>
  );
}

export default function Parser() {
  const [system, setSystem] = useState("openssh");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(null);
  const [out, setOut] = useState(null);
  const [pickN, setPickN] = useState(1);
  const [error, setError] = useState(null);
  const act = (label, fn) => { setBusy(label); setError(null); fn().catch((e) => setError(e.message)).finally(() => setBusy(null)); };
  const pick = (kind) => act("Getting 10 lines…", async () => {
    const d = await api(`/sample/${system}?kind=${kind}`);
    setText(d.lines.join("\n")); setOut(null);
  });
  const run = () => act("Parsing…", async () => {
    const r = await api("/run10", { lines: text, system, upto: "log_analysis" });
    setOut(r); setPickN((r.lines.find((l) => l.fits) || { n: 1 }).n);
  });
  const line = out && out.lines.find((l) => l.n === Number(pickN));
  const la = out && out.steps.log_analysis;
  const g = out && out.grouping;

  return (
    <div className="stack">
      <PageHead title="From raw line to alert">How the parser turns a log line into an event type, and how log analysis decides if it is unusual.</PageHead>
      <Card><Flow steps={STEPS} /></Card>
      <Card>
        <div className="row" style={{ flexWrap: "wrap", marginBottom: 8 }}>
          <label className="small"><b>System</b>&nbsp;<select value={system} onChange={(e) => setSystem(e.target.value)}>{SYS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          <button className="btn alt" disabled={!!busy} onClick={() => pick("alert")}>10 lines from a serious alert</button>
          <button className="btn alt" disabled={!!busy} onClick={() => pick("random")}>10 random lines</button>
        </div>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} placeholder="Paste up to 20 log lines, one per line"
          style={{ width: "100%", ...mono, padding: 8, border: "1px solid var(--rule)", borderRadius: 6, background: "var(--card)", boxSizing: "border-box" }} />
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn" disabled={!!busy || !text.trim()} onClick={run}>Run parser + log analysis</button>
          {busy && <span className="small muted">{busy} (HDFS lines take up to 30 s to fetch)</span>}
        </div>
      </Card>
      {error && <div className="callout crit">{error}</div>}
      {out && line && (
        <Card title="1. One line, step by step" sub={out.steps.parser.says}>
          <label className="small"><b>Line</b>&nbsp;<select value={pickN} onChange={(e) => setPickN(e.target.value)}>
            {out.lines.map((l) => <option key={l.n} value={l.n}>{l.n}{l.fits ? "" : " (does not fit)"}</option>)}</select></label>
          <div className="mt">
            <Stage n="1" label="Raw line"><div style={mono}>{line.text}</div></Stage>
            {line.fits ? <>
              <Stage n="2" label="Split header"><div className="small">time <b>{line.ts || "–"}</b> · component <b>{line.component || "–"}</b> · level <b>{line.level || "–"}</b></div><div style={mono}>{line.message}</div></Stage>
              <Stage n="3" label="Mask variables"><div style={mono}>{line.masked}</div></Stage>
              <Stage n="4" label="Drain3 event type">{line.template
                ? <><div style={mono}>{line.template}</div><div className="small">= <b>{line.event}</b> (T{line.tid})</div></>
                : <Badge kind="fail">NEW event type: never seen in training</Badge>}</Stage>
            </> : <Stage n="2" label="Split header"><span className="small">This line does not fit the {out.system} layout, so it is skipped.</span></Stage>}
          </div>
        </Card>
      )}
      {out && (
        <Card title="2. All lines as event types">
          <table className="small" style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead><tr style={{ textAlign: "left" }}><th>#</th><th>time</th><th>component</th><th>level</th><th>event type</th></tr></thead>
            <tbody>{out.lines.map((l) => (
              <tr key={l.n} style={{ borderTop: "1px solid var(--rule)", cursor: "pointer" }} onClick={() => setPickN(l.n)}>
                <td>{l.n}</td><td>{l.fits ? (l.ts || "–").slice(5, 19) : ""}</td><td>{l.component || ""}</td><td>{l.level || ""}</td>
                <td>{l.fits ? (l.template ? l.event : <Badge kind="fail">NEW</Badge>) : <span className="muted">does not fit</span>}</td></tr>))}</tbody>
          </table>
        </Card>
      )}
      {out && la && (
        <Card title="3. Log analysis" sub={g ? `Lines are grouped into ${g.unit_type === "session" ? "sessions (one per block)" : `${g.window} time windows`}; ${g.templates_learned} event types were learned on the training period.` : null}>
          <p style={{ marginTop: 0 }}><Badge kind={VERDICT[la.verdict]}>{la.verdict}</Badge> <span className="small">{la.says}</span></p>
          <table className="small" style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead><tr style={{ textAlign: "left" }}><th>event type</th><th>lines here</th><th>share of the whole log</th><th></th></tr></thead>
            <tbody>{la.kinds.map((k) => (
              <tr key={String(k.tid)} style={{ borderTop: "1px solid var(--rule)" }}>
                <td>{k.event}</td><td>{k.here}</td><td>{k.new ? "–" : `${k.share_pct}%`}</td>
                <td>{k.new ? <Badge kind="fail">new</Badge> : k.rare ? <Badge kind="warn">rare</Badge> : null}</td></tr>))}</tbody>
          </table>
          {la.inside_alert && <div className="mt small">
            <b>Detectors that fired on this time:</b> {la.inside_alert.severity} alert {la.inside_alert.anomaly_id}
            <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{la.inside_alert.detectors.map((d) => <li key={d}><b>{d}</b>: {DET[d] || d}</li>)}</ul>
            <div className="muted" style={{ marginTop: 4 }}>{la.inside_alert.reason}</div></div>}
        </Card>
      )}
    </div>
  );
}
