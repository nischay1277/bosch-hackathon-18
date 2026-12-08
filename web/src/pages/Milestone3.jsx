import { useEffect, useState } from "react";
import { askInNewChat, navigate, useApi } from "../api.js";
import { int } from "../format.js";
import { Badge, Card, Loading, PageHead, Seg } from "../ui.jsx";
import { FLOWS, Flow, Key } from "../flow.jsx";
import { AfterPlot, PairPlot, RiskPlot } from "../plots.jsx";

const SYS = [["openssh", "OpenSSH"], ["bgl", "BGL"], ["hdfs", "HDFS"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];
const BAND = { "Incident now": "fail", High: "fail", Medium: "warn", Low: "good" };
const pval = (p) => (p == null ? "–" : p < 0.001 ? "p < 0.001" : `p = ${p.toFixed(3)}`);
const pct = (v) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const QUESTIONS = ["Which anomaly is causing this?", "What is this alert correlated with?", "What will happen next?", "What should I do first?"];

export function Section({ id, n, title, sub, children }) {
  return (
    <section id={id} className="stack" style={{ scrollMarginTop: 16 }}>
      <h2 className="mt" style={{ marginBottom: 0 }}><span className="eyebrow" style={{ marginRight: 8 }}>{n}</span>{title}</h2>
      {sub && <p className="small muted" style={{ margin: 0 }}>{sub}</p>}
      {children}
    </section>
  );
}

/** The model card under Prediction: how the risk model was built and tested (from predictor.json). */
export function ModelCard({ how }) {
  if (!how?.kind) return null;
  if (how.test) return (
    <p className="small" style={{ margin: 0 }}>
      <b>How it was tested (BGL, real labels):</b> question "will a serious alert start in the next {how.horizon_min} min?", asked every {how.slot_minutes} min.
      Chosen on validation: {how.chosen} (PR-AUC {Object.entries(how.val_pr_auc).map(([k, v]) => `${k} ${v}`).join(" vs ")}).
      On the test months it never saw: at High it caught {pct(how.test.recall_high)} of alerts with precision {how.test.precision_high} (base rate {how.test.base_rate}).
      {how.lead && ` It warned before ${how.lead.warned_before} of ${how.lead.onsets} incident starts, median ${how.lead.lead_minutes_median} min ahead.`}
    </p>
  );
  return <p className="small" style={{ margin: 0 }}><b>How it works here (no labels):</b> {how.how}. Bands: Medium from {how.medium_threshold}, High from {how.high_threshold}. Not validated.</p>;
}

export default function Milestone3({ arg, rest = [] }) {
  const [system, setSystem] = useState(SYS.some(([s]) => s === rest[0]) ? rest[0] : "openssh");
  const [alerts] = useApi(`/alerts/${system}`);
  const [aid, setAid] = useState(rest[1] || "");
  useEffect(() => {
    if (!alerts?.alerts?.length || alerts.system !== system) return;
    if (!aid) setAid(alerts.alerts[0].anomaly_id);
  }, [alerts]);
  const [d, err] = useApi(aid && alerts?.system === system ? `/m3/${system}/${aid}` : null);
  useEffect(() => { if (arg && d) document.getElementById(arg)?.scrollIntoView({ behavior: "smooth" }); }, [arg, d]);
  const ask = (q) => askInNewChat(`${d.name}: ${q}`, { text: q, dataset: system, anomaly_id: aid });
  const ten = d?.ten_lines;
  const options = alerts?.alerts || [];
  const listed = options.some((a) => a.anomaly_id === aid);

  return (
    <div className="stack">
      <PageHead title="Milestone 3: correlation, prediction, forecasting"
        right={<Seg value={system} options={SYS.map(([value, label]) => ({ value, label }))} onChange={(v) => { setSystem(v); setAid(""); }} />}>
        One serious alert, followed step by step: 10 real log lines, what the Correlation agent links, what the Prediction agent says about risk, and its forecast checked against what really happened. Each step has its flowchart, a plot and the real numbers.
      </PageHead>
      <Card>
        <div className="row" style={{ flexWrap: "wrap" }}>
          <label className="small"><b>Serious alert</b>&nbsp;
            <select value={aid} onChange={(e) => setAid(e.target.value)} style={{ maxWidth: 520 }}>
              {!listed && aid && <option value={aid}>{aid} (demo example)</option>}
              {options.map((a) => <option key={a.anomaly_id} value={a.anomaly_id}>{a.start.slice(0, 16)} · {a.plain}</option>)}
            </select>
          </label>
          {["lines", "correlation", "prediction", "forecasting", "chatbot"].map((s, i) => <button key={s} className="chip" onClick={() => document.getElementById(s)?.scrollIntoView({ behavior: "smooth" })}>{i}. {s === "lines" ? "10 log lines" : s}</button>)}
        </div>
        {d && <p className="small" style={{ marginBottom: 0 }}>Alert <span className="mono">{d.alert.anomaly_id}</span> on the {d.name}, {d.alert.start.slice(0, 16)} to {d.alert.end.slice(11, 16)}: {d.alert.plain} <Badge kind="fail">{d.alert.severity}</Badge> <span className="muted">({d.scope})</span></p>}
      </Card>
      {!d ? <Loading err={err} /> : (<>
        <Section id="lines" n="0" title="10 real log lines" sub={ten.link
          ? `5 lines of "${ten.a_name}" (A) and the "${ten.b_name}" lines (B) that followed, in time order. A is the event the Correlation agent found comes first.`
          : "No link passed the tests for this alert, so these are the two busiest event types in it."}>
          <Card>
            <div className="table-wrap"><table>
              <thead><tr><th></th><th>Log time</th><th>Line</th><th>Event type</th><th>Raw log line{ten.raw ? "" : " (parsed template: this file is too big to re-read live)"}</th></tr></thead>
              <tbody>{ten.lines.map((l) => (
                <tr key={l.line_no}><td><Badge kind={l.role === "A" ? "warn" : "fail"}>{l.role}</Badge></td><td className="mono">{l.ts.slice(11, 19)}</td>
                  <td className="mono small">{int(l.line_no)}</td><td>{l.event}</td><td className="mono small" style={{ wordBreak: "break-all" }}>{l.text}</td></tr>
              ))}</tbody>
            </table></div>
          </Card>
        </Section>

        <Section id="correlation" n="1" title="Correlation: what is connected"
          sub={`A link is kept only if A comes first, a lagged test is significant (p < ${d.correlation.rule.p_max}) and B follows A at least ${d.correlation.rule.lift_min}× more often than chance. We write "A precedes and predicts B", never "A causes B".`}>
          <Card title="How it works"><Flow steps={FLOWS.correlation} /><div className="mt"><Key /></div></Card>
          {d.plots.pair && <Card title={`Plot: ${d.plots.pair.a} (A) and ${d.plots.pair.b} (B) per minute`}><PairPlot pair={d.plots.pair} /></Card>}
          <Card title={`Result: ${d.correlation.links.length} links kept, ${d.correlation.rejected} rejected by the Critic`}>
            {d.correlation.links.length ? (
              <div className="table-wrap"><table>
                <thead><tr><th>A (came first)</th><th></th><th>B (followed)</th><th>Lag</th><th>Lift</th><th>Test</th><th>Picked by</th></tr></thead>
                <tbody>{d.correlation.links.map((l, i) => (
                  <tr key={i}><td><b>{l.cause_name}</b></td><td className="muted">precedes and predicts</td><td><b>{l.effect_name}</b></td>
                    <td className="mono">{l.lag_min} min</td><td className="mono">{l.lift}×</td><td className="mono small">{pval(l.p_value)}</td><td className="small">{l.proposed_by}</td></tr>
                ))}</tbody>
              </table></div>
            ) : <p className="muted">No link passed the tests. The agent does not claim what led to what.</p>}
            {d.correlation.order.length > 0 && <p className="small"><b>Order of events:</b> {d.correlation.order.map((e) => `${e.name} (${e.first_seen.slice(11, 16)})`).join(" → ")}</p>}
            <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{d.correlation.lines.filter((x) => !x.includes("precedes and predicts") && !x.startsWith("Order of events")).map((x, i) => <li key={i}>{x}</li>)}</ul>
          </Card>
        </Section>

        <Section id="prediction" n="2" title="Prediction: how risky is it now"
          sub="The Prediction agent reads the risk model for this system: a band for the chance of more trouble soon, and how that model was tested.">
          <Card title="How it works"><Flow steps={FLOWS.prediction} /></Card>
          {d.plots.risk && <Card title="Plot: risk score around this alert"><RiskPlot risk={d.plots.risk} /></Card>}
          <Card title="Result">
            {d.prediction.hdfs ? <p>{d.prediction.lines[0]}</p> : (<>
              {d.prediction.at_alert?.available && <div className="row"><span>At the time of this alert ({d.prediction.at_alert.at.slice(0, 16)}):</span><Badge kind={BAND[d.prediction.at_alert.band] || "neutral"}>{d.prediction.at_alert.band}</Badge><span className="small muted">risk score {d.prediction.at_alert.risk}</span></div>}
              <div className="row"><span>Now, at the end of this log:</span><Badge kind={BAND[d.prediction.risk.band] || "neutral"}>{d.prediction.risk.band || "n/a"}</Badge><span className="small muted">{d.prediction.risk.kind}</span></div>
              <div className="mt"><ModelCard how={d.prediction.how} /></div>
            </>)}
          </Card>
        </Section>

        <Section id="forecasting" n="3" title="Forecasting: what to expect next, and did it happen?"
          sub="From the links above, the Prediction agent says what to watch for and within how many minutes. Below we check that forecast against the part of the log after the alert, which the agents never saw.">
          <Card title="How it works"><Flow steps={FLOWS.forecasting} /></Card>
          {d.plots.after && <Card title={`Plot: ${d.plots.after.event} after the alert`}><AfterPlot after={d.plots.after} /></Card>}
          <Card title="Result">
            {d.forecast.checks.length ? (<>
              <div className="table-wrap"><table>
                <thead><tr><th>Watch for</th><th>After</th><th>Within</th><th>Did it happen?</th><th>How often anyway</th></tr></thead>
                <tbody>{d.forecast.checks.map((f, i) => (
                  <tr key={i}><td><b>{f.effect_name}</b></td><td>{f.cause_name}</td><td className="mono">{f.within_min} min</td>
                    <td>{f.appeared == null ? <span className="muted">not checked (HDFS)</span> : f.appeared ? <Badge kind="good">yes, {String(f.first_at).slice(11, 16)}</Badge> : <Badge kind="neutral">no</Badge>}</td>
                    <td className="small">{f.base_rate == null ? "–" : `${Math.round(f.base_rate * 100)}% of any ${f.within_min}-min window in the 72 h before`}</td></tr>
                ))}</tbody>
              </table></div>
              <p className="small muted" style={{ marginBottom: 0 }}>Read "how often anyway" next to "did it happen": a forecast that comes true is only impressive if the event is rare otherwise.</p>
            </>) : <p className="muted">{d.forecast.lines[0] || "No tested link to forecast from."}</p>}
          </Card>
        </Section>

        <Section id="chatbot" n="4" title="Ask the chatbot about this alert"
          sub="Opens a chat focused on this alert. The answer streams in: the supervisor's choice, then each specialist's card as it finishes, then the worded answer after code has checked every number.">
          <Card><div className="row" style={{ flexWrap: "wrap" }}>{QUESTIONS.map((q) => <button key={q} className="btn alt" onClick={() => ask(q)}>{q}</button>)}<button className="btn" onClick={() => navigate("/chat")}>Open the chat</button></div></Card>
        </Section>
      </>)}
    </div>
  );
}
