import { useEffect, useState } from "react";
import { navigate, useApi } from "../api.js";
import { Badge, Card, Loading, PageHead } from "../ui.jsx";
import { FLOWS, Flow } from "../flow.jsx";
import { AfterPlot, PairPlot, RiskPlot } from "../plots.jsx";

const SYS = [["openssh", "OpenSSH"], ["bgl", "BGL"], ["hdfs", "HDFS"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];
const BAND = { "Incident now": "fail", High: "fail", Medium: "warn", Low: "good" };
const pct = (v) => `${Math.round((v || 0) * 100)}%`;

const PAGE = {
  correlation: {
    n: 1, title: "Correlation: what comes before what",
    say: ["For one alert, the agent picks pairs of event types and code tests each pair.",
          "A link is kept only if A comes first and B follows A far more often than chance. We say \"A precedes and predicts B\", never \"causes\"."],
  },
  prediction: {
    n: 2, title: "Prediction: how risky is it now",
    say: ["A risk model scores every time slot of the log and turns the score into Low / Medium / High.",
          "On BGL, the system with real failure labels, it is tested on months it never saw. On the others it is an untested trend."],
  },
  forecasting: {
    n: 3, title: "Forecasting: what comes next",
    say: ["From a kept link A → B: if A is in the alert, watch for B in the next few minutes.",
          "We then check the log after the alert: did B happen, and how often does B happen anyway?"],
  },
};

function Result({ page, d }) {
  if (page === "correlation") {
    const l = d.correlation.links[0];
    return l ? <p><b>{l.cause_name}</b> precedes and predicts <b>{l.effect_name}</b>: {l.lag_min} min later, {l.lift}× more often than chance (p {l.p_value < 0.001 ? "< 0.001" : `= ${l.p_value.toFixed(3)}`}).
      <span className="small muted"> {d.correlation.links.length} links kept, {d.correlation.rejected} rejected.</span></p>
      : <p>No link passed the test for this alert. The agent does not guess.</p>;
  }
  if (page === "prediction") {
    if (d.prediction.hdfs) return <p>HDFS is checked block by block: no time-based risk.</p>;
    const a = d.prediction.at_alert, h = d.prediction.how;
    return (<>
      <p>Risk at this alert: <Badge kind={BAND[a?.band] || "neutral"}>{a?.band || "n/a"}</Badge> <span className="small muted">({h?.test ? "tested on real labels" : "untested trend, no labels"})</span></p>
      {h?.test && <p className="small">Tested: at High it caught {pct(h.test.recall_high)} of alerts with precision {h.test.precision_high} (base rate {h.test.base_rate}); warned before {h.lead?.warned_before} of {h.lead?.onsets} incidents, median {h.lead?.lead_minutes_median} min ahead.</p>}
    </>);
  }
  const c = d.forecast.checks.filter((x) => x.appeared).sort((x, y) => (x.base_rate ?? 1) - (y.base_rate ?? 1))[0] || d.forecast.checks[0];
  if (!c) return <p>{d.system === "hdfs" ? "HDFS is checked per block: no time forecast." : "No kept link, so no forecast."}</p>;
  return <p>Watch for <b>{c.effect_name}</b> within {c.within_min} min: {c.appeared ? <Badge kind="good">came true</Badge> : <Badge kind="neutral">did not happen</Badge>}
    <span className="small muted"> · it shows up in {pct(c.base_rate)} of such windows anyway{c.base_rate < 0.2 && c.appeared ? ", so this forecast is informative" : c.appeared ? ", so this is weak evidence" : ""}.</span></p>;
}

export default function Milestone3({ arg, rest = [] }) {
  const page = PAGE[arg] ? arg : "correlation";
  const [ex] = useApi("/examples");
  const [system, setSystem] = useState(SYS.some(([s]) => s === rest[0]) ? rest[0] : "");
  const [aid, setAid] = useState(rest[1] || "");
  useEffect(() => {                     // default: the demo example that shows this page best
    if (system || !ex) return;
    const e = ex.examples;
    const best = page === "prediction" ? e.bgl : page === "forecasting"
      ? Object.values(e).filter((x) => x.forecast?.base_rate != null).sort((a, b) => a.forecast.base_rate - b.forecast.base_rate)[0] : (e.bgl || e.openssh);
    if (best) { setSystem(best.system); setAid(best.anomaly_id); }
  }, [ex]);
  const [alerts] = useApi(system ? `/alerts/${system}` : null);
  useEffect(() => { if (alerts?.system === system && !aid && alerts.alerts.length) setAid(alerts.alerts[0].anomaly_id); }, [alerts]);
  const [d, err] = useApi(system && aid ? `/m3/${system}/${aid}` : null);
  const p = PAGE[page];
  const go = (s, a) => navigate(`/m3/${page}/${s}/${a}`);

  return (
    <div className="stack">
      <PageHead eyebrow={`Milestone 3 · ${p.n}`} title={p.title} />
      <Card><Flow steps={FLOWS[page]} /></Card>
      <Card>{p.say.map((x, i) => <p key={i} style={{ margin: i ? "6px 0 0" : 0 }}>{x}</p>)}</Card>
      <Card title="Example on a real alert" right={
        <span className="row small">
          <select value={system} onChange={(e) => { setSystem(e.target.value); setAid(""); }}>{SYS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <select value={aid} onChange={(e) => go(system, e.target.value) || setAid(e.target.value)} style={{ maxWidth: 260 }}>
            {aid && !(alerts?.alerts || []).some((a) => a.anomaly_id === aid) && <option value={aid}>demo example</option>}
            {(alerts?.alerts || []).map((a) => <option key={a.anomaly_id} value={a.anomaly_id}>{a.start.slice(0, 16)} · {a.plain.slice(0, 40)}</option>)}
          </select>
        </span>}>
        {!d ? <Loading err={err} /> : (<>
          <p className="small muted" style={{ marginTop: 0 }}>{d.name}, {d.alert.start.slice(0, 16)}: {d.alert.plain}</p>
          <Result page={page} d={d} />
          {page === "correlation" && d.plots.pair && <PairPlot pair={d.plots.pair} />}
          {page === "prediction" && d.plots.risk && <RiskPlot risk={d.plots.risk} />}
          {page === "forecasting" && d.plots.after && <AfterPlot after={d.plots.after} />}
        </>)}
      </Card>
    </div>
  );
}
