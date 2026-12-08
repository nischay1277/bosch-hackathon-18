import { useEffect, useMemo, useState } from "react";
import { navigate, useApi } from "../api.js";
import { Badge, Card, Loading, PageHead } from "../ui.jsx";
import { Flow } from "../flow.jsx";

// Evidence graph + root-cause ranking for one alert (backend: logpulse/xai/rootcause.py, GET /api/graph/{system}/{alert}).
const SYS = [["openssh", "OpenSSH"], ["bgl", "BGL"], ["hdfs", "HDFS"], ["proxifier", "Proxifier"], ["healthapp", "HealthApp"], ["windows", "Windows"]];
const STEPS = [
  { who: "data", title: "Alert" },
  { who: "code", title: "Timeline", text: "the hour before and during" },
  { who: "agent", title: "Correlation", text: "links the Critic kept" },
  { who: "code", title: "Graph", text: "event types joined by links" },
  { who: "code", title: "Rank", text: "links it starts × how early it appeared" },
  { who: "data", title: "Root-cause candidate", text: "where to look first" },
];
const W = 176, H = 62, GX = 104, GY = 22, PAD = 16, TOP = 52;   // TOP: room for arcs over the boxes

/** Columns by depth (longest chain of links before the node), rows by first appearance. */
function layout(nodes, edges) {
  const depth = Object.fromEntries(nodes.map((n) => [n.id, 0]));
  for (let k = 0; k < nodes.length; k++) for (const e of edges) depth[e.to] = Math.max(depth[e.to], Math.min(depth[e.from] + 1, nodes.length));
  const cols = {};
  [...nodes].sort((a, b) => a.order - b.order).forEach((n) => (cols[depth[n.id]] ||= []).push(n));
  const pos = {};
  Object.entries(cols).forEach(([c, list]) => list.forEach((n, r) => { pos[n.id] = { x: PAD + c * (W + GX), y: TOP + r * (H + GY), c: +c, r }; }));
  const ncol = Object.keys(cols).length, nrow = Math.max(...Object.values(cols).map((l) => l.length));
  return { pos, width: PAD * 2 + ncol * W + (ncol - 1) * GX, height: TOP + PAD + nrow * H + (nrow - 1) * GY };
}

function Graph({ g, sel, onSel }) {
  const { pos, width, height } = useMemo(() => layout(g.nodes, g.edges), [g]);
  const rootId = g.root?.id;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", maxHeight: 460, height: "auto", display: "block" }} role="img"
      aria-label={`Evidence graph: ${g.nodes.length} event types, ${g.edges.length} links; root-cause candidate ${g.root?.name || "none"}`}>
      <defs><marker id="eg-a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#6f5f48" /></marker></defs>
      {g.edges.map((e, i) => {
        const a = pos[e.from], b = pos[e.to];
        if (!a || !b) return null;
        const arc = b.c - a.c !== 1;                 // skips a column, or same column: arc over the boxes, top to top
        let d, lx, ly;
        if (arc) {
          const x1 = a.x + W / 2 + 20, x2 = b.x + W / 2 - 20, top = Math.min(a.y, b.y), cy = top - 30 - (i % 2) * 12;
          d = `M${x1},${a.y} C${x1},${cy} ${x2},${cy} ${x2},${b.y}`; lx = (x1 + x2) / 2; ly = cy + 6;
        } else {
          const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2;
          d = `M${x1},${y1} C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}`; lx = (x1 + x2) / 2; ly = (y1 + y2) / 2 - 6;
        }
        return (
          <g key={i}>
            <path d={d} fill="none" stroke="#6f5f48" strokeWidth="1.6" markerEnd="url(#eg-a)" />
            <text x={lx} y={ly} textAnchor="middle" fontSize="10.5" fill="#2a1f14" style={{ paintOrder: "stroke", stroke: "#fbf6ea", strokeWidth: 4 }}>{e.lift}× · {e.lag_min} min</text>
          </g>
        );
      })}
      {g.nodes.map((n) => {
        const p = pos[n.id], root = n.id === rootId, on = sel === n.id;
        const bar = root ? "#a8481f" : "#3b6e8f", fill = root ? "#f6d9c2" : "#dde7ef";
        return (
          <g key={n.id} onClick={() => onSel(n.id)} style={{ cursor: "pointer" }}>
            <rect x={p.x} y={p.y} width={W} height={H} rx="6" fill={fill} stroke={bar} strokeWidth={on ? 2.6 : 1} />
            <rect x={p.x} y={p.y} width={W} height="5" rx="2" fill={bar} />
            <text x={p.x + 8} y={p.y + 18} fontSize="9" fontWeight="700" fontFamily="var(--mono)" fill="#2a1f14">{root ? "ROOT-CAUSE CANDIDATE" : `RANK ${n.rank}`}</text>
            <text x={p.x + 8} y={p.y + 34} fontSize="12" fontWeight="700" fill="#2a1f14">{n.name.length > 24 ? n.name.slice(0, 23) + "…" : n.name}</text>
            <text x={p.x + 8} y={p.y + 50} fontSize="10.5" fill="#2a1f14">appeared #{n.order} · starts {n.starts} link{n.starts === 1 ? "" : "s"}</text>
          </g>
        );
      })}
    </svg>
  );
}

const DNAME = { LGBM: "LightGBM", D5: "IsolationForest (D5)" };

function Explain({ xp, err }) {
  if (!xp) return <Card title="Why the detector flagged it"><Loading err={err} /></Card>;
  if (!xp.shap.length) return <Card title="Why the detector flagged it"><p style={{ margin: 0 }}>No SHAP for this alert: {xp.why_none}.</p></Card>;
  return (
    <Card title="Why the detector flagged it" sub={`SHAP on ${DNAME[xp.detector] || xp.detector}: how much each feature pushed this alert's score up. ${xp.source}.`}>
      <ShapView xp={xp} />
    </Card>
  );
}

/** SHAP bars + the counterfactual sentence (also used by the live run page). */
export function ShapView({ xp }) {
  const max = Math.max(...xp.shap.map((s) => Math.abs(s.value)), 1e-9);
  const cf = xp.counterfactual;
  return (
    <>
      <table className="small" style={{ width: "100%", borderCollapse: "collapse" }}>
        <tbody>{xp.shap.map((s) => (
          <tr key={s.feature} title={`${s.feature}: SHAP ${s.value}`} style={{ borderTop: "1px solid var(--rule)" }}>
            <td style={{ padding: "4px 8px 4px 0", width: "45%" }}>{s.label}</td>
            <td style={{ padding: "4px 0" }}>
              <div style={{ height: 10, width: `${Math.max(2, (Math.abs(s.value) / max) * 100)}%`, background: s.value >= 0 ? "#a8481f" : "#3b6e8f", borderRadius: "0 4px 4px 0" }} />
            </td>
            <td style={{ padding: "4px 0 4px 8px", textAlign: "right", fontFamily: "var(--mono)", width: 70 }}>{s.value > 0 ? "+" : ""}{s.value}</td>
          </tr>))}</tbody>
      </table>
      {cf && (
        <p style={{ marginBottom: 0 }}>
          <b>Counterfactual:</b> set <i>{cf.label}</i> from {cf.from_value} back to its normal (training median) value {cf.to_value}: the score goes to {cf.new_score} vs the threshold {cf.threshold}, so the alert is{" "}
          <Badge kind={cf.flips_to_normal ? "pass" : "fail"}>{cf.flips_to_normal ? "back to normal" : "still flagged"}</Badge>
        </p>)}
    </>
  );
}

export default function EvidenceGraph({ arg, rest = [] }) {
  const [ex] = useApi("/examples");
  const [system, setSystem] = useState(SYS.some(([s]) => s === arg) ? arg : "");
  const [aid, setAid] = useState(rest[0] || "");
  const [sel, setSel] = useState(null);
  useEffect(() => { if (!system && ex) { const b = ex.examples.bgl || ex.examples.openssh; setSystem(b.system); setAid(b.anomaly_id); } }, [ex]);
  const [alerts] = useApi(system ? `/alerts/${system}` : null);
  useEffect(() => { if (alerts?.system === system && !aid && alerts.alerts.length) setAid(alerts.alerts[0].anomaly_id); }, [alerts]);
  const [g, err] = useApi(system && aid ? `/graph/${system}/${aid}` : null);
  const [gl] = useApi(g ? `/graph/${system}/${aid}?lines=1` : null);      // raw first lines: one archive pass, a few seconds
  const [xp, xerr] = useApi(system && aid ? `/explain/${system}/${aid}` : null);
  useEffect(() => setSel(g?.root?.id || null), [g]);
  const node = g && (gl || g).nodes.find((n) => n.id === sel);
  const pick = (s, a) => { setSystem(s); setAid(a); navigate(`/graph/${s}/${a}`); };

  return (
    <div className="stack">
      <PageHead eyebrow="Milestone 3 · stretch goal" title="Evidence graph: root cause">
        The event types in one alert, joined by the links the Critic kept. The top-ranked one is where to look first: a candidate, not proof.
      </PageHead>
      <Card><Flow steps={STEPS} /></Card>
      <Card title="Graph for a real alert" right={
        <span className="row small">
          <select value={system} onChange={(e) => pick(e.target.value, "")}>{SYS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <select value={aid} onChange={(e) => pick(system, e.target.value)} style={{ maxWidth: 260 }}>
            {aid && !(alerts?.alerts || []).some((a) => a.anomaly_id === aid) && <option value={aid}>demo example</option>}
            {(alerts?.alerts || []).map((a) => <option key={a.anomaly_id} value={a.anomaly_id}>{a.start.slice(0, 16)} · {a.plain.slice(0, 40)}</option>)}
          </select>
        </span>}>
        {!g ? <Loading err={err} /> : !g.nodes.length ? <p>No link was kept for this alert, so there is no graph. ({g.rejected} rejected by the Critic.)</p> : (<>
          <p className="small muted" style={{ marginTop: 0 }}>{g.name}, {String(g.alert.start).slice(0, 16)}: {g.alert.plain} · <Badge kind={g.alert.severity === "High" ? "fail" : "warn"}>{g.alert.severity}</Badge></p>
          {g.root && <p style={{ marginTop: 0 }}>Look first at <b>{g.root.name}</b>: it starts {g.root.starts} of the {g.edges.length} links and was #{g.root.order} to appear in the alert window.</p>}
          <Graph g={g} sel={sel} onSel={setSel} />
          <p className="small muted">Arrow = "A precedes and predicts B" (how many times more often than chance · minutes later). Click a box for its evidence. {g.rejected} link{g.rejected === 1 ? "" : "s"} rejected by the Critic.</p>
        </>)}
      </Card>
      {g && node && (
        <Card title={`Evidence: ${node.name}`}>
          <p className="small" style={{ marginTop: 0 }}>Rank {node.rank} · appeared #{node.order} in the alert window ({String(node.first_seen).slice(0, 16)}) · {node.during} lines during the alert vs {node.expected} expected{node.new ? " · NEW event type" : ""}</p>
          <p className="small" style={{ margin: "4px 0" }}>Starts: {g.edges.filter((e) => e.from === node.id).map((e) => g.nodes.find((n) => n.id === e.to)?.name).join(", ") || "none"} · Follows: {g.edges.filter((e) => e.to === node.id).map((e) => g.nodes.find((n) => n.id === e.from)?.name).join(", ") || "none"}</p>
          <div className="small"><b>First raw line</b> ({node.first_line}):</div>
          <div style={{ fontFamily: "var(--mono)", fontSize: 12, wordBreak: "break-all", background: "var(--sunk)", padding: 8, borderRadius: 6 }}>{node.first_text || (gl ? "(not found)" : "Reading the archive…")}</div>
        </Card>
      )}
      {system && aid && <Explain xp={xp?.anomaly_id === aid ? xp : null} err={xerr} />}
      {g && g.nodes.length > 0 && (
        <Card title="Ranking" sub={`Score = links it starts × earliness (1 = appeared first, down to 1/${g.nodes.length}).`}>
          <table className="small" style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead><tr style={{ textAlign: "left" }}><th>rank</th><th>event type</th><th>links it starts</th><th>appeared</th><th>earliness</th><th>score</th></tr></thead>
            <tbody>{g.nodes.map((n) => (
              <tr key={n.id} onClick={() => setSel(n.id)} style={{ borderTop: "1px solid var(--rule)", cursor: "pointer", fontWeight: n.id === g.root?.id ? 700 : 400 }}>
                <td>{n.rank}</td><td>{n.name}</td><td>{n.starts}</td><td>#{n.order}</td><td>{n.earliness}</td><td>{n.score}</td></tr>))}</tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
