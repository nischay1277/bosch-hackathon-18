// Milestone 3 plots: hand-built SVG, thin marks, recessive axes, crosshair + tooltip on hover.
// Two-series colours (A = mustard, B = clay) checked with the dataviz palette validator on the paper surface:
// colour-blind separation passes; contrast is below 3:1 for mustard, so every plot has a legend, direct labels and a table nearby.
import { useLayoutEffect, useRef, useState } from "react";

export const COL = { a: "#c4931f", b: "#a8481f", line: "var(--brown)", grid: "var(--rule)", ink: "var(--ink-2)" };
const PAD = { l: 34, r: 92, t: 10, b: 22 };

function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(640);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function ticks(max) {
  if (max <= 1) return [0, 1];
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => max / s <= 4) || Math.ceil(max / 4);
  const out = [];
  for (let v = 0; v <= max; v += step) out.push(+v.toFixed(4));
  return out;
}

/** Generic frame: x = row index, y from 0. series: [{key, name, color, kind: "line"|"bar"}]. shade: [fromIdx, toIdx, label]. */
function Frame({ rows, series, height = 220, yMax, yFmt = (v) => v, shade = [], marks = [], dots = [], tip }) {
  const [ref, W] = useWidth();
  const [hover, setHover] = useState(null);
  const n = rows.length, H = height;
  const max = yMax ?? Math.max(1, ...rows.flatMap((r) => series.map((s) => r[s.key] || 0)));
  const x = (i) => PAD.l + (i / Math.max(n - 1, 1)) * (W - PAD.l - PAD.r);
  const y = (v) => H - PAD.b - (v / max) * (H - PAD.t - PAD.b);
  const bw = Math.max(1, (W - PAD.l - PAD.r) / Math.max(n, 1) - 2);
  const onMove = (e) => {
    const box = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - box.left - PAD.l) / (W - PAD.l - PAD.r)) * (n - 1));
    setHover(i >= 0 && i < n ? i : null);
  };
  const last = rows[n - 1] || {};
  return (
    <div ref={ref} style={{ position: "relative" }}>
      <svg width={W} height={H} onMouseMove={onMove} onMouseLeave={() => setHover(null)} style={{ display: "block" }}>
        {shade.map(([a, b, label], k) => (
          <g key={k}><rect x={x(a)} y={PAD.t} width={Math.max(2, x(b) - x(a))} height={H - PAD.t - PAD.b} fill="var(--sand)" opacity="0.7" />
            <text x={x(a) + 4} y={PAD.t + 11} fontSize="10" fill={COL.ink}>{label}</text></g>
        ))}
        {ticks(max).map((v) => (
          <g key={v}><line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} stroke={COL.grid} strokeWidth="0.5" />
            <text x={PAD.l - 6} y={y(v) + 3} fontSize="10" fill={COL.ink} textAnchor="end">{yFmt(v)}</text></g>
        ))}
        {[0, Math.floor((n - 1) / 2), n - 1].filter((i) => rows[i]).map((i) => <text key={i} x={x(i)} y={H - 6} fontSize="10" fill={COL.ink} textAnchor="middle">{rows[i].t}</text>)}
        {series.map((s) => s.kind === "bar"
          ? rows.map((r, i) => r[s.key] ? <rect key={`${s.key}${i}`} x={x(i) - bw / 2} y={y(r[s.key])} width={bw} height={H - PAD.b - y(r[s.key])} rx="2" fill={s.color} /> : null)
          : null)}
        {[...series].reverse().filter((s) => s.kind !== "bar").map((s) => {          /* first series drawn last, on top, with a surface halo */
          const pts = rows.map((r, i) => `${x(i)},${y(r[s.key] || 0)}`).join(" ");
          return <g key={s.key}><polyline points={pts} fill="none" stroke="var(--card)" strokeWidth="5" strokeLinejoin="round" />
            <polyline points={pts} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" /></g>;
        })}
        {series.filter((s) => s.kind !== "bar").map((s) => (
          <text key={s.key} x={W - PAD.r + 6} y={y(last[s.key] || 0) + 4} fontSize="11" fill="var(--ink)">{s.name.length > 14 ? s.name.slice(0, 13) + "…" : s.name}</text>
        ))}
        {dots.map((i) => <circle key={i} cx={x(i)} cy={y(rows[i][series[0].key])} r="4.5" fill={COL.b} stroke="var(--card)" strokeWidth="2" />)}
        {marks.map(([i, label], k) => (
          <g key={k}><line x1={x(i)} x2={x(i)} y1={PAD.t} y2={H - PAD.b} stroke="var(--ink)" strokeDasharray="3 3" strokeWidth="1" />
            <text x={x(i) + 4} y={H - PAD.b - 4} fontSize="10" fill="var(--ink)">{label}</text></g>
        ))}
        {hover != null && <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={H - PAD.b} stroke="var(--ink)" strokeWidth="0.75" />}
      </svg>
      {hover != null && rows[hover] && (
        <div className="tooltip" style={{ left: Math.min(x(hover) + 10, W - 180), top: 8 }}>{tip(rows[hover])}</div>
      )}
    </div>
  );
}

const Legend = ({ items }) => (
  <div className="row small" style={{ gap: 14, margin: "2px 0 6px" }}>
    {items.map(([c, label, kind]) => <span key={label} className="row" style={{ gap: 6 }}>
      <svg width="16" height="10">{kind === "dot" ? <circle cx="8" cy="5" r="4" fill={c} /> : kind === "box" ? <rect width="16" height="10" fill={c} opacity="0.7" /> : <rect y="3" width="16" height="4" rx="2" fill={c} />}</svg>{label}</span>)}
  </div>
);

/** Correlation: A and B per minute around the alert. */
export function PairPlot({ pair }) {
  const rows = pair.rows;
  const a = rows.findIndex((r) => r.t === pair.alert_from), b = rows.findIndex((r) => r.t === pair.alert_to);
  return (<>
    <Legend items={[[COL.a, `A: ${pair.a} (came first)`], [COL.b, `B: ${pair.b} (followed)`], ["var(--sand)", "alert window", "box"]]} />
    <Frame rows={rows} series={[{ key: "a", name: "A", color: COL.a }, { key: "b", name: "B", color: COL.b }]}
      shade={a >= 0 ? [[a, b >= 0 ? b : a, "alert"]] : []}
      tip={(r) => <><b>{r.t}</b><br />A {pair.a}: {r.a} lines<br />B {pair.b}: {r.b} lines</>} />
    <p className="small muted" style={{ margin: "4px 0 0" }}>Lines per minute, one hour either side of the alert. The test itself looks at the 7 days before the alert (1-minute counts, lags up to 10 min) and found B follows A about {pair.lag_min} min later; this plot zooms in on the alert.</p>
  </>);
}

/** Prediction: the risk score over the day around the alert, with the real alerts (BGL has labels). */
export function RiskPlot({ risk }) {
  const rows = risk.rows;
  const at = rows.findIndex((r) => r.t >= risk.alert_at);
  const dots = rows.map((r, i) => (r.alert ? i : -1)).filter((i) => i >= 0);
  return (<>
    <Legend items={[[COL.line, "risk score"], ...(risk.labelled ? [[COL.b, "a real alert started in this slot", "dot"]] : [])]} />
    <Frame rows={rows} series={[{ key: "risk", name: "risk", color: COL.line }]} yMax={1} yFmt={(v) => v.toFixed(1)} dots={dots}
      marks={at >= 0 ? [[at, "this alert"]] : []}
      tip={(r) => <><b>{r.t}</b><br />risk {r.risk} · band {r.band}{r.alert ? <><br />real alert in this slot</> : null}</>} />
    <p className="small muted" style={{ margin: "4px 0 0" }}>12 hours either side of the alert. {risk.labelled ? "Dots are real labelled alerts the model was scored against." : "No labels on this system: the score is an unsupervised trend."}</p>
  </>);
}

/** Forecasting: the watched event after the alert, with the forecast window shaded. */
export function AfterPlot({ after }) {
  const rows = after.rows;
  const a = rows.findIndex((r) => r.t === after.alert_end), b = rows.findIndex((r) => r.t === after.window_to);
  return (<>
    <Legend items={[[COL.b, `${after.event} lines per minute`], ["var(--sand)", `forecast window: ${after.within_min} min after the alert`, "box"]]} />
    <Frame rows={rows} series={[{ key: "n", name: after.event, color: COL.b, kind: "bar" }]}
      shade={a >= 0 ? [[a, b >= 0 ? b : rows.length - 1, "forecast window"]] : []} marks={a >= 0 ? [[a, "alert ends"]] : []}
      tip={(r) => <><b>{r.t}</b><br />{after.event}: {r.n} lines</>} />
  </>);
}
