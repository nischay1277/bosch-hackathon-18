import { navigate, useApi } from "../api.js";
import { compact, int } from "../format.js";
import { Badge, Card, Loading, PageHead } from "../ui.jsx";

const BAND = { "Incident now": "fail", High: "fail", Medium: "warn", Low: "good" };
const KIND = (k) => (!k ? "" : k.includes("unsupervised") ? "unsupervised trend (no labels, not validated)" : k.includes("supervised") ? "risk tested on real labels" : k.includes("session") ? "checked block by block, no time-based risk" : "unsupervised trend (no labels, not validated)");

/** Serious alerts over the whole log, one bar per week / day / hour. */
function Bars({ series, per }) {
  const W = 520, H = 64, max = Math.max(...series.map((s) => s.n), 1), w = W / Math.max(series.length, 1);
  return (
    <svg viewBox={`0 0 ${W} ${H + 14}`} style={{ width: "100%", height: 78, display: "block" }} role="img" aria-label={`Serious alerts per ${per}`}>
      {series.map((s, i) => {
        const h = s.n ? Math.max(2, (s.n / max) * H) : 0;
        return <rect key={i} x={i * w + 1} y={H - h} width={Math.max(w - 2, 1)} height={h} fill="var(--clay)"><title>{`${s.t}: ${s.n} serious`}</title></rect>;
      })}
      <line x1="0" x2={W} y1={H} y2={H} stroke="var(--rule)" />
      <text x="0" y={H + 12} fontSize="10" fill="var(--ink-2)">{series[0]?.t}</text>
      <text x={W} y={H + 12} fontSize="10" fill="var(--ink-2)" textAnchor="end">{series[series.length - 1]?.t}</text>
    </svg>
  );
}

function SystemCard({ r }) {
  const [d] = useApi(`/systems/${r.system}`);
  return (
    <Card title={`${r.name} · ${r.sub}`} right={<Badge kind={BAND[r.risk_band_now] || "neutral"}>{r.band_plain}</Badge>}>
      {!d ? <p className="muted">Loading…</p> : (<>
        <div className="stats" style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 8 }}>
          <div><span className="small muted">Log lines</span><br /><b>{compact(d.lines)}</b></div>
          <div><span className="small muted">Time span</span><br /><b>{d.days} days</b></div>
          <div><span className="small muted">Checked as</span><br /><b>{compact(d.units)}</b> <span className="small">{d.unit}</span></div>
          <div><span className="small muted">Event types</span><br /><b>{int(d.event_types)}</b></div>
        </div>
        <p className="small" style={{ margin: "10px 0 4px" }}>
          <b>Alerts in the whole log:</b> <Badge kind="fail">{int(d.high)} serious</Badge> <Badge kind="warn">{int(d.medium)} medium</Badge> <Badge kind="neutral">{int(d.low)} low</Badge>
          <span className="muted"> · {(d.high_share * 100).toFixed(2)}% of {d.unit.split(" (")[0]} were serious</span>
        </p>
        <Bars series={d.series} per={d.per} />
        <p className="small muted" style={{ margin: "2px 0 6px" }}>Serious alerts per {d.per}, {d.from.slice(0, 10)} to {d.to.slice(0, 10)}{d.peak ? ` · busiest ${d.per}: ${d.peak.t} with ${int(d.peak.n)}` : ""}</p>
        <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
          <li>Last day of the log: {int(r.high_anomalies_last_day_of_log)} serious (usual {r.high_per_day_usual} a day{r.vs_usual != null ? `, ${r.vs_usual}× usual` : ""}).</li>
          {d.latest && <li>Latest serious alert: {d.latest.start}, {d.latest.plain}.</li>}
          <li>Risk now: {r.band_plain}, {KIND(r.risk_kind)}. {d.labelled ? "Has real failure labels." : "No labels: results come from injected test anomalies."}</li>
          {r.system === "hdfs" && <li>HDFS is counted per block, not per time window, so its numbers are far larger: one alert = one block whose messages look like a failure.</li>}
          {d.sliced && <li>Read: {d.sliced}.</li>}
        </ul>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn" onClick={() => navigate(`/alerts/${r.system}`)}>Serious alerts</button>
          {d.latest && <button className="btn alt" onClick={() => navigate(`/m3/correlation/${r.system}/${d.latest.anomaly_id}`)}>Correlation and prediction for the latest</button>}
        </div>
      </>)}
    </Card>
  );
}

export default function Systems() {
  const [d, err] = useApi("/systems");
  if (!d) return <Loading err={err} />;
  const urgent = d.systems.filter((r) => ["Incident now", "High"].includes(r.risk_band_now));
  return (
    <div className="stack">
      <PageHead title="Systems at risk">
        {urgent.length ? `${urgent.length} of ${d.systems.length} systems need attention: ${urgent.map((r) => `${r.name} (${r.band_plain.toLowerCase()})`).join(", ")}.` : `All ${d.systems.length} systems look normal.`}
        {" "}Each card shows the whole log, not only its last day: how big it is, how it is checked, every alert by severity and when the serious ones happened.
      </PageHead>
      <div className="grid g2">{d.systems.map((r) => <SystemCard key={r.system} r={r} />)}</div>
      <p className="small muted">Ranked by risk now, then serious alerts in the last day vs that system's usual day. {d.note}.</p>
    </div>
  );
}
