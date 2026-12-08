import { useState } from "react";
import { navigate, useApi } from "../api.js";
import { int } from "../format.js";
import { COL } from "../plots.jsx";
import { Badge, Card, Loading, PageHead, Seg } from "../ui.jsx";

// Trend analysis (backend: logpulse/detect/trends.py, GET /api/trends/{system}). Every number comes from code.
const SYS = [["bgl", "BGL"], ["hdfs", "HDFS"], ["openssh", "OpenSSH"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];
const STATE = {
  rising: ["warn", "Rising"], falling: ["neutral", "▼ Falling"], steady: ["neutral", "● Steady"],
  short: ["neutral", "Not enough history yet"], none: ["neutral", "None found"],
};

const num = (v) => (v > 0 && v < 0.1 ? "under 0.1" : v.toLocaleString("en-US"));

/** Bars that always fit their card: the SVG stretches, and the axis text is plain HTML so it is never cut off. */
function Bars({ rows, id, from, tip }) {
  const [hover, setHover] = useState(null);
  const n = rows.length, H = 100, step = 1000 / n, max = Math.max(1, ...rows.map((r) => r[id]));
  const onMove = (e) => {
    const box = e.currentTarget.getBoundingClientRect();
    setHover(Math.min(n - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * n))));
  };
  return (
    <div style={{ position: "relative" }}>
      <div className="spread small muted"><span>peak {int(max)}</span>{from != null && <span>shaded = now</span>}</div>
      <svg viewBox={`0 0 1000 ${H}`} preserveAspectRatio="none" width="100%" height="130" style={{ display: "block", borderBottom: "1px solid var(--rule)" }}
        onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img" aria-label={`Bar chart, peak ${max}`}>
        {from != null && <rect x={from * step} y="0" width={(n - from) * step} height={H} fill="var(--sand)" />}
        {rows.map((r, i) => (r[id] ? <rect key={r.t} x={i * step} width={Math.max(step * 0.8, 1)} y={H - Math.max(1.5, (r[id] / max) * H)}
          height={Math.max(1.5, (r[id] / max) * H)} fill={COL.line} /> : null))}
        {hover != null && <rect x={hover * step} y="0" width={step} height={H} fill="var(--ink)" opacity="0.15" />}
      </svg>
      <div className="spread small muted"><span>{rows[0].t.slice(0, 10)}</span><span>{rows[n - 1].t.slice(0, 10)}</span></div>
      {hover != null && rows[hover] && <div className="tooltip" style={{ left: hover < n / 2 ? "55%" : "5%", top: 20 }}>{tip(rows[hover])}</div>}
    </div>
  );
}

function Measure({ id, m, rows, at, period }) {
  const s = m.status[at];
  const [kind, word] = STATE[s.state];
  const shown = rows.slice(0, at + 1);                         // nothing after the "as of" point is drawn
  return (
    <Card title={m.name} sub={`${int(m.total)} lines in the whole log`} right={<Badge kind={kind}>{word}</Badge>}>
      {m.total === 0 ? <p className="muted">This system's log has no lines of this kind.</p> : (<>
        <p className="small" style={{ margin: "0 0 6px" }}>
          {s.recent != null ? <>Now <b>{num(s.recent)}</b> per period, usually <b>{num(s.usual)}</b>.</> : "No judgement at this point."}
        </p>
        <Bars rows={shown} id={id} from={s.from}
          tip={(r) => <><b>{r.t}</b><br />{m.name}: {int(r[id])}<br />{r.lines ? `of ${int(r.lines)} lines` : "no logs in this period"} ({period})</>} />
      </>)}
    </Card>
  );
}

function View({ d }) {
  const last = d.rows.length - 1;
  const [at, setAt] = useState(last);
  const ids = Object.keys(d.metrics);
  const recent = d.rows.slice(Math.max(0, at - 11), at + 1);
  return (<>
    <Card title={`As of ${d.rows[at].t}`} sub={`Each bar is ${d.period}. Move back in time to see what was known then.`}
      right={<button className="chip" disabled={at === last} onClick={() => setAt(last)}>End of log</button>}>
      <input type="range" min={0} max={last} value={at} onChange={(e) => setAt(+e.target.value)} aria-label="As of" style={{ width: "100%" }} />
      <p className="small muted" style={{ margin: "4px 0 0" }}>{d.rule}</p>
    </Card>
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(420px, 100%), 1fr))", gap: 16 }}>
      {ids.map((id) => <Measure key={id} id={id} m={d.metrics[id]} rows={d.rows} at={at} period={d.period} />)}
    </div>
    <Card title="The same numbers as a table" sub="The last 12 periods up to the point above">
      <div className="table-wrap"><table>
        <thead><tr><th>Period starting</th><th>All lines</th>{ids.map((id) => <th key={id}>{d.metrics[id].name}</th>)}</tr></thead>
        <tbody>{recent.map((r) => (
          <tr key={r.t}><td className="mono">{r.t}</td><td>{int(r.lines)}</td>{ids.map((id) => <td key={id}>{int(r[id])}</td>)}</tr>
        ))}</tbody>
      </table></div>
    </Card>
  </>);
}

export default function Trends({ arg }) {
  const system = SYS.some(([s]) => s === arg) ? arg : "bgl";
  const [d, err] = useApi(`/trends/${system}`);
  return (
    <div className="stack">
      <PageHead title="Trends" right={<Seg value={system} options={SYS.map(([value, label]) => ({ value, label }))} onChange={(v) => navigate(`/trends/${v}`)} />}>
        Errors, warnings, timeouts and restarts over the whole log, and whether each is rising, steady or falling. Counted by code from the parsed lines.
      </PageHead>
      {d && d.system === system ? <View key={system} d={d} /> : <Loading err={err} />}
    </div>
  );
}
