import { navigate, useApi } from "../api.js";
import { int } from "../format.js";
import { Badge, Card, Loading, PageHead } from "../ui.jsx";

const BAND = { "Incident now": "fail", High: "fail", Medium: "warn", Low: "good" };
const KIND = (k) => (!k ? "" : k.includes("supervised") ? "risk tested on real labels" : k.includes("session") ? "sessions: no time-based risk" : "unsupervised trend (no labels)");

export default function Systems() {
  const [d, err] = useApi("/systems");
  if (!d) return <Loading err={err} />;
  const urgent = d.systems.filter((r) => ["Incident now", "High"].includes(r.risk_band_now));
  return (
    <div className="stack">
      <PageHead title="Systems at risk">
        {urgent.length ? `${urgent.length} of ${d.systems.length} systems need attention: ${urgent.map((r) => `${r.name} (${r.band_plain.toLowerCase()})`).join(", ")}.` : `All ${d.systems.length} systems look normal.`}
        {" "}Ranked by risk now, then serious alerts in the last day of each log against that system's usual day.
      </PageHead>
      <div className="grid g3">
        {d.systems.map((r) => (
          <Card key={r.system} title={r.name} sub={r.sub} right={<Badge kind={BAND[r.risk_band_now] || "neutral"}>{r.band_plain}</Badge>}>
            <div className="kpi" style={{ border: 0, padding: 0 }}>
              <div className="value">{int(r.high_anomalies_last_day_of_log)}</div>
              <div className="sub">serious alerts in the last day of the log · usual {r.high_per_day_usual} a day{r.vs_usual != null ? ` · ${r.vs_usual}× usual` : ""}</div>
            </div>
            <p className="small muted">{KIND(r.risk_kind)}</p>
            <div className="row">
              <button className="btn" onClick={() => navigate(`/alerts/${r.system}`)}>Serious alerts</button>
              <button className="btn alt" onClick={() => navigate("/chat")}>Ask about it</button>
            </div>
          </Card>
        ))}
      </div>
      <p className="small muted">{d.note}.</p>
    </div>
  );
}
