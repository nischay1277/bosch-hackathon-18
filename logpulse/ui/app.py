"""LogPulse dashboard (read-only). Run:  streamlit run logpulse/ui/app.py --server.address 127.0.0.1"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from logpulse.common import config  # noqa: E402

st.set_page_config(page_title="LogPulse", layout="wide")
SEV_COLOR = {"High": "#d62728", "Medium": "#ff7f0e", "Low": "#bcbd22"}


def _json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


@st.cache_data(show_spinner=False)
def load(ds: str, name: str) -> pd.DataFrame:
    p = config.processed_dir(ds) / name
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


def ready(ds: str) -> bool:
    return (config.processed_dir(ds) / "units.parquet").exists()


datasets = [d for d in config.DATASETS if ready(d)]
st.sidebar.title("LogPulse")
st.sidebar.caption("Predictive incident intelligence · agents decide, tools compute, code gates")
page = st.sidebar.radio("Page", ["Overview", "Explore", "Anomalies", "Evaluation", "Agents", "Findings"])
ds = st.sidebar.selectbox("Dataset", datasets) if page not in ("Overview",) else None
if st.sidebar.button("Reload data"):
    st.cache_data.clear()

# ---------------- Overview ----------------
if page == "Overview":
    st.header("All systems")
    rows = []
    for d in datasets:
        prof = _json(config.processed_dir(d) / "profile.json")
        an = load(d, "anomalies.parquet")
        ev = _json(config.artifacts_dir(d) / "evaluation.json")
        units = load(d, "units.parquet")
        after = an.merge(units[["unit_id", "split"]], on="unit_id") if len(an) else an
        after = after[after["split"] != "train"] if len(after) else after
        if ev.get("kind") == "labelled":
            quality = f"F1 {ev['ensemble_any']['f1']} · MCC {ev['ensemble_any']['mcc']} (test)"
        elif ev:
            quality = f"SYNTHETIC: detect {ev.get('mean_detection_rate')} · FP {ev.get('false_positive_rate')}"
        else:
            quality = "-"
        rows.append({"dataset": d, "labelled": config.DATASETS[d].labelled, "events": prof.get("events"),
                     "span": prof.get("time_span"), "templates": (prof.get("templates_learned") or 0) + (prof.get("templates_new_after_freeze") or 0),
                     "units": len(units), "unit": f"{prof.get('unit_type')} {prof.get('window') or ''}",
                     "High (val+test)": int((after["severity"] == "High").sum()) if len(after) else 0,
                     "Medium": int((after["severity"] == "Medium").sum()) if len(after) else 0,
                     "quality": quality})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("Unlabelled datasets are scored with injected SYNTHETIC anomalies; HDFS/BGL with real labels on a "
               "chronological test split (60/20/20), thresholds frozen on train/validation.")

# ---------------- Explore ----------------
elif page == "Explore":
    prof = _json(config.processed_dir(ds) / "profile.json")
    st.header(f"{ds}: profile")
    c = st.columns(5)
    c[0].metric("Events", f"{prof.get('events', 0):,}")
    c[1].metric("Event types", f"{prof.get('templates_learned', 0)} + {prof.get('templates_new_after_freeze', 0)} new")
    c[2].metric("Header split", f"{prof.get('header_split_pct')}%")
    c[3].metric("Components", prof.get("components"))
    c[4].metric("Units", f"{prof.get('unit_type')} {prof.get('window') or ''}")
    st.caption(f"{prof.get('time_from')} → {prof.get('time_to')} · parse {prof.get('parse_seconds')} s"
               + (" · year assumed (log has no year)" if prof.get("year_assumed") else "")
               + (" · archive truncated (partial download)" if prof.get("archive_truncated") else ""))
    units = load(ds, "units.parquet")
    if len(units):
        u = units.set_index("start")
        freq = "10min" if ds == "hdfs" else None
        if freq:
            u = u[["n_lines", "n_error"]].resample(freq).sum()
        fig = go.Figure()
        fig.add_bar(x=u.index, y=u["n_lines"], name="lines", marker_color="#9ecae1")
        fig.add_scatter(x=u.index, y=u["n_error"], name="error lines", line=dict(color="#d62728"))
        an = load(ds, "anomalies.parquet")
        if len(an) and ds != "hdfs":
            hi = an[an["severity"] == "High"]
            fig.add_scatter(x=hi["start"], y=[u["n_lines"].max()] * len(hi), mode="markers", name="High anomaly",
                            marker=dict(color="#d62728", symbol="triangle-down", size=9))
        for split in ("val", "test"):
            s = units.loc[units["split"] == split, "start"]
            if len(s):
                fig.add_vline(x=s.min(), line_dash="dot", annotation_text=f"{split} starts")
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h"))
        st.plotly_chart(fig, use_container_width=True)
    cols = st.columns(2)
    cols[0].subheader("Top event types")
    cols[0].dataframe(pd.DataFrame(prof.get("top_templates", [])), hide_index=True, use_container_width=True)
    cols[1].subheader("Lines by category (keyword tags)")
    cols[1].dataframe(pd.Series(prof.get("lines_by_category", {}), name="lines").to_frame(), use_container_width=True)
    if config.DATASETS[ds].labelled:
        st.write("Anomaly ratio by split:", prof.get("anomaly_ratio_by_split"))

# ---------------- Anomalies ----------------
elif page == "Anomalies":
    st.header(f"{ds}: anomalies")
    an, units = load(ds, "anomalies.parquet"), load(ds, "units.parquet")
    if an.empty:
        st.info("No anomalies yet. Run: python -m logpulse.cli detect --dataset " + ds)
    else:
        an = an.merge(units[["unit_id", "split"]], on="unit_id", how="left")
        f = st.columns(3)
        sev = f[0].multiselect("Severity", ["High", "Medium", "Low"], ["High", "Medium"])
        splits = f[1].multiselect("Split", ["train", "val", "test"], ["val", "test"])
        an = an[an["severity"].isin(sev) & an["split"].isin(splits)]
        f[2].metric("Shown", len(an))
        view = an.assign(detectors=an["detectors"].map(", ".join))[
            ["anomaly_id", "start", "end", "severity", "detectors", "score", "split", "reason"]]
        st.dataframe(view.head(500), hide_index=True, use_container_width=True, height=300)
        pick = st.selectbox("Evidence drawer", an["anomaly_id"].head(500))
        if pick:
            a = an[an["anomaly_id"] == pick].iloc[0]
            st.subheader(f"{pick} · {a['severity']} · {a['start']}")
            st.write(a["reason"])
            ev = load(ds, "evidence.parquet")
            for _, e in ev[ev["evidence_id"].isin(list(a["evidence_ids"]))].iterrows():
                with st.expander(f"{e['kind']} · {e['evidence_id']} · {e['ref']}", expanded=e["kind"] in ("log_lines", "template")):
                    if e["kind"] == "log_lines":
                        st.code(e["summary"].replace(" | ", "\n"), language=None)
                    else:
                        st.write(e["summary"])
            expl = _json(config.processed_dir(ds) / "explanations.json").get(pick)
            if expl:
                sh = pd.DataFrame(expl["shap"])
                fig = go.Figure(go.Bar(x=sh["value"], y=sh["feature"], orientation="h",
                                       marker_color=["#d62728" if v > 0 else "#1f77b4" for v in sh["value"]]))
                fig.update_layout(height=260, title=f"SHAP top features ({expl['detector']}): red pushes toward anomaly",
                                  margin=dict(l=10, r=10, t=40, b=10), yaxis=dict(autorange="reversed"))
                st.plotly_chart(fig, use_container_width=True)
                cf = expl["counterfactual"]
                st.info(f"Counterfactual: set **{cf['feature']}** from {cf['from_value']} to the training median "
                        f"{cf['to_value']} → score {cf['new_score']} vs threshold {cf['threshold']}: "
                        f"**{'back to normal' if cf['flips_to_normal'] else 'still flagged'}**")
            elif len(an):
                st.caption("SHAP/counterfactual are computed for the top 30 val/test anomalies flagged by D5 or LightGBM.")

# ---------------- Evaluation ----------------
elif page == "Evaluation":
    st.header(f"{ds}: evaluation")
    ev = _json(config.artifacts_dir(ds) / "evaluation.json")
    thr = _json(config.artifacts_dir(ds) / "thresholds.json")
    if not ev:
        st.info("Run: python -m logpulse.cli evaluate --dataset " + ds)
    elif ev.get("kind") == "labelled":
        st.caption(f"Real labels · chronological test split: {ev['test_units']:,} units over {ev['test_days']} days · "
                   f"anomaly ratio {ev['anomaly_ratio_test']}")
        rows = {**ev["detectors"], "Ensemble (any)": ev["ensemble_any"], "Ensemble (High)": ev["ensemble_high"]}
        st.dataframe(pd.DataFrame(rows).T[["precision", "recall", "f1", "mcc", "pr_auc", "flagged",
                                           "false_alarms_per_day"]], use_container_width=True)
    else:
        st.warning("SYNTHETIC: no labels for this dataset. Anomalies were injected into untouched test units and "
                   "scored with the frozen detectors.")
        c = st.columns(2)
        c[0].metric("Mean detection rate (synthetic)", ev.get("mean_detection_rate"))
        c[1].metric("False-positive rate on untouched test units", ev.get("false_positive_rate"))
        st.dataframe(pd.DataFrame(ev.get("types", {})).T, use_container_width=True)
    st.subheader("Frozen thresholds")
    st.dataframe(pd.DataFrame(thr).T, use_container_width=True)
    acc = _json(config.artifacts_dir(ds) / "parser_accuracy.json")
    if acc:
        st.subheader("Parser accuracy vs official HDFS templates")
        st.json(acc)

# ---------------- Agents ----------------
elif page == "Agents":
    st.header("Agent trace")
    runs = sorted(config.RUNS_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not runs:
        st.info("Run: python -m logpulse.cli run --dataset all")
    else:
        run = st.selectbox("Run", [p.stem for p in runs])
        tr = pd.read_json(config.RUNS_DIR / f"{run}.jsonl", lines=True)
        dec = tr[tr["event"].isin(["plan", "decision", "verdict", "error"])]
        st.subheader("Decisions")
        for _, r in dec.iterrows():
            detail = {k: v for k, v in r.items() if k not in ("ts", "run_id", "node", "event", "dataset")
                      and not (isinstance(v, float) and pd.isna(v))}
            st.markdown(f"`{r['ts']}` **{r['node']}** · {r['dataset'] or ''} · {r['event']}")
            st.json(detail, expanded=False)
        st.subheader("All steps")
        st.dataframe(tr[["ts", "node", "dataset", "event"]], hide_index=True, use_container_width=True)
    an = _json(config.processed_dir(ds) / "analysis.json") if ds else {}

# ---------------- Findings ----------------
elif page == "Findings":
    st.header(f"{ds}: findings")
    an = _json(config.processed_dir(ds) / "analysis.json")
    fd = _json(config.processed_dir(ds) / "findings.json")
    if not fd:
        st.info("Run: python -m logpulse.cli run --dataset " + ds)
    else:
        st.markdown(f"> {an.get('summary')}")
        st.caption(f"written by {an.get('generated_by')} · critic rounds {an.get('rounds')} · gate "
                   f"{'passed' if an.get('gate', {}).get('passed') else 'FAILED'} · detectors {an.get('detectors')}")
        for c in an.get("caveats", []):
            st.warning(c)
        cols = st.columns(2)
        cols[0].subheader("Early signals")
        for s in fd.get("early_signals", []) or ["none above 3x lift"]:
            cols[0].write("• " + s)
        cols[1].subheader("Affected components")
        for s in fd.get("affected_components", []):
            cols[1].write("• " + s)
        st.subheader("Top anomalies")
        for r in fd.get("top_anomalies", []):
            a = r["anomaly"]
            with st.expander(f"{a['severity']} · {a['start']} · {a['anomaly_id']}"):
                st.write(a["reason"])
                for e in r["evidence"]:
                    st.markdown(f"- **{e['kind']}** `{e['evidence_id']}` {e['ref']}: {e['summary'][:300]}")
        with st.expander("Critic history"):
            st.json(an.get("critic_history", []))
