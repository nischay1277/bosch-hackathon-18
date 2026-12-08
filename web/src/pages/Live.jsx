import { useRef, useState } from "react";
import { api, askAlert, navigate, streamPost } from "../api.js";
import { Badge, Card, PageHead } from "../ui.jsx";
import { WHO } from "../flow.jsx";
import { ShapView } from "./EvidenceGraph.jsx";

// Example logs: 10 real lines from a serious alert; the seed makes the same lines come back every time.
const EXAMPLES = [["bgl", 3, "BGL supercomputer"], ["openssh", 3, "OpenSSH login server"], ["healthapp", 3, "HealthApp"],
  ["proxifier", 1, "Proxifier"], ["windows", 6, "Windows"], ["hdfs", 2, "HDFS (10 s to fetch)"]];
const SYS = [["", "Auto-detect"], ["openssh", "OpenSSH"], ["bgl", "BGL"], ["hdfs", "HDFS"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];

// [stage key, name, who, what it does]
const MILESTONES = [
  ["Milestone 1 · Setup and exploration", [
    ["read", "Read the lines", "code", "Which system's header layout fits these lines?"],
    ["profile", "System profile", "data", "What the pipeline learned from this system's whole log"],
    ["parser", "Parse", "code", "Split each header, mask numbers and IDs, match the frozen Drain3 event type"]]],
  ["Milestone 2 · Anomaly detection and the Log analysis agent", [
    ["log_analysis", "Log analysis", "agent", "How rare is each event type, any new ones, inside a known alert?"],
    ["explain", "Why the detector flagged it", "model", "SHAP and a counterfactual on the alert's model detector"]]],
  ["Milestone 3 · Correlation and prediction", [
    ["correlation", "Correlation", "agent", "Does A precede and predict B? Granger test + lift on the 168 h before"],
    ["prediction", "Prediction", "agent", "Risk band at the time of the last line"],
    ["forecasting", "Forecasting", "agent", "What to watch for next, checked against the log after these lines"]]],
  ["Milestone 4 · Advisor: recommendation", [
    ["recommendation", "Recommendation", "agent", "Runbook search (BM25) on what was seen; nothing runs until a person approves"]]],
];
const ORDER = MILESTONES.flatMap(([, st]) => st.map(([k]) => k));
const VERDICT = { anomaly: "fail", "worth a look": "warn", normal: "pass" };
const BAND = { "Incident now": "fail", High: "fail", Medium: "warn", Low: "pass" };
const SEV = { High: "fail", Medium: "warn", Low: "neutral" };
const num = (x) => (typeof x === "number" ? x.toLocaleString("en") : x);

function Tag({ who }) {
  const [label, bg, bar] = WHO[who];
  return <span style={{ fontFamily: "var(--mono)", fontSize: 10, padding: "1px 6px", borderRadius: 4, background: bg, borderLeft: `3px solid ${bar}` }}>{label.toUpperCase()}</span>;
}

function Body({ k, got }) {
  const d = got[k]?.data;
  if (!d) return null;
  if (k === "read") {
    const fits = d.detected.fits;
    return <span><b>{d.system}</b>: {fits[d.system]} of {d.n_lines} lines fit its header layout. Others: {Object.entries(fits).filter(([s]) => s !== d.system).map(([s, n]) => `${s} ${n}`).join(" · ")}</span>;
  }
  if (k === "profile") return (
    <span>{d.file}: <b>{num(d.lines_read)}</b> lines over {String(d.time_span).split(",")[0]} ({String(d.time_from).slice(0, 10)} → {String(d.time_to).slice(0, 10)}) ·{" "}
      {d.components} components · <b>{d.templates_learned}</b> event types learned · alerts are judged per {d.window} {String(d.unit_type).replace("_", " ")} ·{" "}
      {d.labelled ? `labelled (${(d.label_ratio_lines * 100).toFixed(1)}% of lines are failures)` : "no labels"}</span>);
  if (k === "parser") {
    const lines = got.parse?.data.lines || [];
    return (<>
      <div>{d.says}</div>
      <div className="table-wrap" style={{ marginTop: 6 }}><table className="small">
        <thead><tr><th>#</th><th>Time</th><th>Level</th><th>Component</th><th>Event type</th></tr></thead>
        <tbody>{lines.map((l) => <tr key={l.n}><td>{l.n}</td><td className="mono" style={{ whiteSpace: "nowrap" }}>{l.ts ? l.ts.slice(5, 19) : "–"}</td><td>{l.level || "–"}</td><td>{l.component || "–"}</td><td>{l.fits ? l.event : <span className="muted">does not fit</span>}</td></tr>)}</tbody>
      </table></div>
      <details className="small" style={{ marginTop: 4 }}><summary>Masked message → event type, per line</summary>
        {lines.filter((l) => l.fits).map((l) => <div key={l.n} className="mono" style={{ fontSize: 11, wordBreak: "break-all", margin: "4px 0" }}>{l.n}: {l.masked} <span className="muted">→ {l.template || "new event type"}</span></div>)}
      </details>
    </>);
  }
  if (k === "log_analysis") {
    const a = d.inside_alert;
    return (<>
      <div><Badge kind={VERDICT[d.verdict]}>{d.verdict}</Badge> {d.says}</div>
      <ul style={{ margin: "4px 0" }}>{d.kinds.map((x) => <li key={String(x.tid)}>{x.event}: {x.here} here, {x.share_pct}% of all lines {x.new ? <b>· NEW</b> : x.rare ? <b>· rare</b> : ""}</li>)}</ul>
      {a && <div><Badge kind={SEV[a.severity]}>{a.severity}</Badge> alert {a.anomaly_id} at {a.start}, flagged by {a.detectors.join(", ")}</div>}
    </>);
  }
  if (k === "explain") return d.shap.length ? <ShapView xp={d} /> : <span>No SHAP: {d.why_none}.</span>;
  if (k === "correlation") return (<>
    <div>{d.says}</div>
    <ul style={{ margin: "4px 0" }}>{d.links.slice(0, 4).map((l, i) => <li key={i}><b>{l.a}</b> precedes and predicts <b>{l.b}</b>: {l.lag_min} min later, {l.lift}× more often than chance</li>)}</ul>
  </>);
  if (k === "prediction") return <span>{d.band && <Badge kind={BAND[d.band] || "neutral"}>{d.band}</Badge>} {d.says}</span>;
  if (k === "forecasting") return (<>
    <div>{d.says}</div>
    <ul style={{ margin: "4px 0" }}>{d.checks.map((c, i) => <li key={i}>Watch for <b>{c.watch}</b> within {c.within_min} min: {c.appeared ? `came true at ${String(c.first_at).slice(11, 16)}` : "did not happen"}</li>)}</ul>
  </>);
  if (k === "recommendation") return (<>
    <div>{d.says}</div>
    <ul style={{ margin: "4px 0" }}>{d.actions.map((a) => <li key={a.action_id}><b>{a.action_id}</b> {a.action} <span className="muted">(impact: {a.impact}; risk: {a.risk})</span></li>)}</ul>
  </>);
  return null;
}

export default function Live() {
  const [system, setSystem] = useState("");
  const [text, setText] = useState("");
  const [got, setGot] = useState({});
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const queue = useRef([]);

  // Stages can finish within milliseconds of each other; they are shown one by one (0.35 s apart) so you can follow them.
  // The time beside each stage is the real time it finished on the server.
  const run = async (lines, sys) => {
    setGot({}); setError(null); setBusy("Running…"); queue.current = [];
    let streamDone = false;
    const timer = setInterval(() => {
      const e = queue.current.shift();
      if (e) setGot((g) => ({ ...g, [e.stage]: e }));
      else if (streamDone) { clearInterval(timer); setBusy(null); }
    }, 350);
    try {
      await streamPost("/live", { lines, system: sys || null }, (e) => {
        if (e.stage === "error") setError(e.data);
        else queue.current.push(e);
      });
    } catch (err) { setError(err.message); }
    streamDone = true;
  };
  const example = async (ds, seed) => {
    setBusy("Fetching 10 lines from a serious alert…"); setGot({}); setError(null);
    try {
      const d = await api(`/sample/${ds}?kind=alert&seed=${seed}`);
      setSystem(ds); setText(d.lines.join("\n"));
      await run(d.lines, ds);
    } catch (err) { setError(err.message); setBusy(null); }
  };

  const done = !!got.done;
  const next = ORDER.find((k) => !got[k]);
  const status = (k) => got[k] ? "done" : done || (k === "explain" && got.log_analysis && !got.log_analysis.data.inside_alert) ? "skipped" : busy && k === next ? "running" : "waiting";
  const alert = got.log_analysis?.data.inside_alert;
  const sysName = got.profile?.data.name;

  return (
    <div className="stack">
      <PageHead eyebrow="End to end" title="Live run: from raw lines to a recommendation">
        Pick example logs and watch every step of Milestones 1 to 4 run on them, in order. Same frozen parser, detectors, tests and runbooks as the full pipeline.
      </PageHead>
      <Card title="1. Pick example logs (or paste your own)">
        <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
          {EXAMPLES.map(([ds, seed, label]) => <button key={ds} className="btn alt" disabled={!!busy} onClick={() => example(ds, seed)}>{label}</button>)}
        </div>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} placeholder="Or paste up to 20 log lines here, one per line"
          style={{ width: "100%", marginTop: 8, fontFamily: "var(--mono)", fontSize: 12, padding: 8, border: "1px solid var(--rule)", borderRadius: 6, background: "var(--card)", boxSizing: "border-box" }} />
        <div className="row" style={{ marginTop: 8 }}>
          <label className="small"><b>System</b>&nbsp;<select value={system} onChange={(e) => setSystem(e.target.value)}>{SYS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          <button className="btn" disabled={!!busy || !text.trim()} onClick={() => run(text.split("\n"), system)}>Run live</button>
          {busy && <span className="small muted">{busy}</span>}
          {done && <span className="small"><b>Done in {got.done.data.seconds} s</b>{sysName ? ` · ${sysName}` : ""}</span>}
        </div>
      </Card>
      {error && <div className="callout crit">{error}</div>}
      {MILESTONES.map(([title, stages]) => (
        <Card key={title} title={title}>
          <ol className="acts" style={{ margin: 0 }}>
            {stages.map(([k, name, who, what]) => {
              const s = status(k);
              return (
                <li key={k} style={{ display: "grid", gridTemplateColumns: "170px minmax(0, 1fr)", gap: 10, alignItems: "start", opacity: s === "waiting" ? 0.45 : 1 }}>
                  <div>
                    <Tag who={who} /> <span className="small muted">{s === "done" ? `✓ ${got[k].t} s` : s === "running" ? "running…" : s}</span>
                    <div><b>{name}</b></div>
                  </div>
                  <div className="small">{s === "done" ? <Body k={k} got={got} /> : <span className="muted">{what}</span>}</div>
                </li>
              );
            })}
          </ol>
        </Card>
      ))}
      {done && alert && (
        <Card title="Next: approve in the advisor chat">
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            <button className="btn alt" onClick={() => navigate(`/graph/${got.read.data.system}/${alert.anomaly_id}`)}>Open this alert's evidence graph</button>
            <button className="btn alt" onClick={() => askAlert(got.read.data.system, sysName, { anomaly_id: alert.anomaly_id, plain: `${alert.severity} alert at ${alert.start}` })}>Ask the chatbot about this alert</button>
          </div>
        </Card>
      )}
    </div>
  );
}
