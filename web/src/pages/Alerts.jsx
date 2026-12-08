import { useState } from "react";
import { askAlert, navigate, useApi } from "../api.js";
import { int } from "../format.js";
import { Badge, Card, Loading, PageHead, Seg } from "../ui.jsx";

const SYS = [["openssh", "OpenSSH"], ["bgl", "BGL"], ["hdfs", "HDFS"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];

export default function Alerts({ arg }) {
  const system = SYS.some(([s]) => s === arg) ? arg : "openssh";
  const [d, err] = useApi(`/alerts/${system}`);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const ask = (a) => { setBusy(a.anomaly_id); askAlert(system, d.name, a).catch((e) => { setError(e.message); setBusy(null); }); };
  return (
    <div className="stack">
      <PageHead title="Serious alerts" right={<Seg value={system} options={SYS.map(([value, label]) => ({ value, label }))} onChange={(v) => navigate(`/alerts/${v}`)} />}>
        Alerts the detectors marked serious (two or more detectors agree, or an error spike). Pick one and the whole team investigates it: what happened, what is connected, what may happen next, and what to do.
      </PageHead>
      {error && <div className="callout crit">{error}</div>}
      {!d ? <Loading err={err} /> : (
        <Card title={`${d.name}: ${int(d.total_high)} serious alerts in the whole log`} sub="Spread over the whole log, at most 40 shown">
          <div className="table-wrap"><table>
            <thead><tr><th>When (log time)</th><th>What the detectors saw</th><th>Detectors</th><th>Alert id</th><th></th></tr></thead>
            <tbody>{d.alerts.map((a) => (
              <tr key={a.anomaly_id}>
                <td className="mono">{a.start.slice(0, 16)}</td>
                <td>{a.plain}</td>
                <td>{a.detectors.map((x) => <Badge key={x} kind="neutral">{x}</Badge>)}</td>
                <td className="mono small">{a.anomaly_id}</td>
                <td><button className="chip" disabled={!!busy} onClick={() => ask(a)}>{busy === a.anomaly_id ? "Opening…" : "Ask the team"}</button></td>
              </tr>
            ))}</tbody>
          </table></div>
        </Card>
      )}
    </div>
  );
}
