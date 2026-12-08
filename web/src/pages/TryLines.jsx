import { useState } from "react";
import { api } from "../api.js";
import { Badge, Card, PageHead } from "../ui.jsx";
import { FLOWS, Flow } from "../flow.jsx";

const SYS = [["", "Auto-detect"], ["openssh", "OpenSSH"], ["bgl", "BGL"], ["hdfs", "HDFS"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];
const STEP = [["parser", "Parser", "code"], ["log_analysis", "Log analysis", "agent"], ["correlation", "Correlation", "agent"],
  ["prediction", "Prediction", "agent"], ["forecasting", "Forecasting", "agent"], ["recommendation", "Recommendation", "agent"]];
const VERDICT = { anomaly: "fail", "worth a look": "warn", normal: "good" };
const BAND = { "Incident now": "fail", High: "fail", Medium: "warn", Low: "good" };

function Detail({ k, s }) {
  if (k === "log_analysis") return <span><Badge kind={VERDICT[s.verdict]}>{s.verdict}</Badge> {s.kinds.filter((x) => x.new || x.rare).slice(0, 3).map((x) => x.event).join(", ")}</span>;
  if (k === "correlation") return <ul>{s.links.slice(0, 3).map((l, i) => <li key={i}><b>{l.a}</b> precedes and predicts <b>{l.b}</b>: {l.lag_min} min later, {l.lift}× more often than chance</li>)}</ul>;
  if (k === "prediction") return s.band ? <Badge kind={BAND[s.band] || "neutral"}>{s.band}</Badge> : null;
  if (k === "forecasting") return <ul>{s.checks.map((c, i) => <li key={i}>Watch for <b>{c.watch}</b> within {c.within_min} min: {c.appeared ? `came true at ${String(c.first_at).slice(11, 16)}` : "did not happen"}; {Math.round((c.base_rate || 0) * 100)}% of such windows have it anyway</li>)}</ul>;
  if (k === "recommendation") return <ul>{s.actions.map((a) => <li key={a.action_id}><b>{a.action_id}</b> {a.action}</li>)}</ul>;
  return null;
}

export default function TryLines() {
  const [system, setSystem] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(null);
  const [out, setOut] = useState(null);
  const [error, setError] = useState(null);
  const act = (label, fn) => { setBusy(label); setError(null); fn().catch((e) => setError(e.message)).finally(() => setBusy(null)); };
  const pick = (kind) => act(kind === "alert" ? "Getting 10 lines from a serious alert…" : "Getting 10 random lines…", async () => {
    const d = await api(`/sample/${system || "openssh"}?kind=${kind}`);
    setText(d.lines.join("\n")); setOut(null);
  });
  const run = () => act("Running Milestone 3…", async () => setOut(await api("/run10", { lines: text, system: system || null })));

  return (
    <div className="stack">
      <PageHead title="Try 10 log lines">Paste log lines, or pick 10 real ones, then run the whole Milestone 3 chain on them.</PageHead>
      <Card><Flow steps={FLOWS.m3} /></Card>
      <Card>
        <div className="row" style={{ flexWrap: "wrap", marginBottom: 8 }}>
          <label className="small"><b>System</b>&nbsp;<select value={system} onChange={(e) => setSystem(e.target.value)}>{SYS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          <button className="btn alt" disabled={!!busy} onClick={() => pick("alert")}>10 lines from a serious alert</button>
          <button className="btn alt" disabled={!!busy} onClick={() => pick("random")}>10 random lines</button>
        </div>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={10} placeholder="Paste up to 20 log lines here, one per line"
          style={{ width: "100%", fontFamily: "var(--mono)", fontSize: 12, padding: 8, border: "1px solid var(--rule)", borderRadius: 6, background: "var(--card)", boxSizing: "border-box" }} />
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn" disabled={!!busy || !text.trim()} onClick={run}>Run Milestone 3</button>
          {busy && <span className="small muted">{busy} (HDFS lines take up to 30 s to fetch: an 11-million-line archive)</span>}
        </div>
      </Card>
      {error && <div className="callout crit">{error}</div>}
      {out && (
        <Card title={`Result: ${out.system}${out.steps.parser.auto ? " (auto-detected)" : ""} · ${out.seconds} s`} sub="Each agent's output, in order. Code tools only: no number here comes from the AI.">
          <ol className="acts" style={{ margin: 0 }}>
            {STEP.map(([k, name, who]) => (
              <li key={k} style={{ display: "grid", gridTemplateColumns: "150px 1fr", gap: 10, alignItems: "start" }}>
                <div><span className="small muted" style={{ fontFamily: "var(--mono)", fontSize: 10 }}>{who.toUpperCase()}</span><br /><b>{name}</b></div>
                <div className="small">{out.steps[k].says}<div style={{ marginTop: 4 }}><Detail k={k} s={out.steps[k]} /></div></div>
              </li>
            ))}
          </ol>
          <details className="mt"><summary className="small">The lines, as the parser read them</summary>
            <div className="table-wrap"><table>
              <thead><tr><th>#</th><th>Time</th><th>Event type</th><th>Line</th></tr></thead>
              <tbody>{out.lines.map((l) => <tr key={l.n}><td>{l.n}</td><td className="mono small">{l.ts ? l.ts.slice(5, 19) : "–"}</td><td>{l.fits ? l.event : <span className="muted">does not fit</span>}</td><td className="mono small" style={{ wordBreak: "break-all" }}>{l.text}</td></tr>)}</tbody>
            </table></div>
          </details>
        </Card>
      )}
    </div>
  );
}
