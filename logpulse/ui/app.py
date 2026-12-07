"""LogPulse dashboard (read-only). Run:  streamlit run logpulse/ui/app.py --server.address 127.0.0.1"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from logpulse.common import config  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(config.REPO_ROOT / ".env", override=True)       # pick up LLM_MODEL even if the server started earlier

st.set_page_config(page_title="LogPulse", page_icon="📈", layout="wide")
LLM = os.environ.get("LLM_MODEL") or "none (rules path)"


def _json(p: Path) -> dict:
    return json.loads(p.read_text()) if p.exists() else {}


@st.cache_data(show_spinner=False)
def load(ds: str, name: str) -> pd.DataFrame:
    p = config.processed_dir(ds) / name
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


datasets = [d for d in config.DATASETS if (config.processed_dir(d) / "units.parquet").exists()]
st.sidebar.title("📈 LogPulse")
st.sidebar.caption("Multi-agent log intelligence · agents decide, tools compute, code gates")
page = st.sidebar.radio("Page", ["1 · Workflow", "2 · Dataset findings", "3 · Try 10 logs (live agents)",
                                 "4 · Anomaly explorer", "5 · Agent trace"])
st.sidebar.info(f"**LLM:** `{LLM}` (Ollama, local)\n\n**Models:** Drain3 · robust z-score · cosine distance · "
                "IsolationForest · LightGBM (HDFS/BGL) · SHAP")
if st.sidebar.button("Reload data"):
    st.cache_data.clear()

FLOW = """digraph G { rankdir=TB; nodesep=0.3; ranksep=0.5; node [shape=box, style="rounded,filled", fontname=Helvetica, fontsize=11];
raw [label="Raw logs\\n(.zip / .tar.gz stream)", fillcolor="#eeeeee"];
orch [label="Orchestrator agent\\nplan + routing\\n(LLM)", fillcolor="#c6dbef"];
parser [label="Parser agent\\nheader layout\\n(LLM, tested)", fillcolor="#c6dbef"];
drain [label="Drain3 tool\\nfrozen templates", fillcolor="#fdd0a2"];
units [label="Units + counts\\nsessions / windows", fillcolor="#fdd0a2"];
det [label="Detectors\\nD1 new · D2 mix · D3 spike\\nD5 IForest · LightGBM", fillcolor="#fdd0a2"];
ev [label="Evidence tool\\nraw lines · SHAP\\ncounterfactual", fillcolor="#fdd0a2"];
la [label="Log Analysis agent\\ninvestigation loop\\n(LLM + tools)", fillcolor="#c6dbef"];
critic [label="Critic agent\\nchecks proposals\\n(≤2 rounds)", fillcolor="#c6dbef"];
gate [label="Code gate\\nnumbers must be facts", fillcolor="#c7e9c0"];
out [label="findings.json\\ndashboard", fillcolor="#eeeeee"];
{rank=same; raw; orch; parser; drain; units;} {rank=same; out; gate; critic; la; ev; det;}
raw->orch->parser->drain->units; units->det; det->ev->la->critic->gate->out;
critic->la [label="revise", style=dashed, constraint=false]; }"""

COMPONENTS = pd.DataFrame([
    ["Orchestrator agent", "agent (LLM)", LLM, "list of datasets / 10 raw lines", "plan (order, steps) / which system the lines came from", "plan check rejects invalid plans"],
    ["Parser agent", "agent (LLM)", LLM, "200 sampled lines (IPs masked)", "header layout (regex) saved in layout.json", "must split ≥99% of the first 200k lines; ≤3 tries; built-in fallback"],
    ["Drain3 template tool", "tool / model", "Drain3 (sim 0.4, depth 4)", "message text", "event type (template id), NEW if never seen", "learn on train, then frozen"],
    ["Template naming", "agent (LLM)", LLM, "top 40 templates", "plain-English names", "no digits allowed; cached"],
    ["Units + baseline", "tool", "DuckDB / pandas", "events", "sessions or time windows, counts, train median/MAD", "chronological 60/20/20 split"],
    ["D1 new event", "model", "rule", "unit", "count of never-seen event types", "limit from validation"],
    ["D2 count distance", "model", "cosine distance", "event mix", "distance to training mix", "train 99.5th pct"],
    ["D3 spike", "model", "robust z-score (log counts)", "error / line counts", "z-score", "max(3.5, train 99.5th pct)"],
    ["D5 IsolationForest", "model", "scikit-learn, 200 trees", "shares + log counts + rates", "isolation score (+ SHAP)", "train 99.5th pct"],
    ["LightGBM", "model (supervised)", "LightGBM, HDFS/BGL only", "same features + labels", "incident probability (+ SHAP)", "threshold = best F1 on validation"],
    ["Severity vote", "code", "noisy-OR of validation precision / vote count", "detector flags", "High / Medium / Low", "frozen"],
    ["Log Analysis agent", "agent (LLM + tools)", LLM, "candidate anomalies", "chooses what to open; confirm / downgrade / escalate + reason", "tool budget 14 calls, 180 s"],
    ["Critic agent", "agent", "rules check", "proposals + tool facts", "accept / reject, send back (≤2 rounds); drift check", "—"],
    ["Code gate", "code", "validator", "all agent text", "pass, or rules text if a number is not in the facts", "LLM never produces a number"],
], columns=["Component", "Type", "LLM / model", "What goes in", "What comes out", "Guardrail"])

# ---------------- 1. Workflow ----------------
if page.startswith("1"):
    st.title("How LogPulse works")
    st.caption("Blue = agents (decide) · orange = tools and ML models (compute) · green = code gate (checks)")
    st.graphviz_chart(FLOW, use_container_width=True)
    st.subheader("Every component: what goes in, what comes out")
    st.dataframe(COMPONENTS, hide_index=True, use_container_width=True)
    st.subheader("How each system is doing")
    cols = st.columns(3)
    for k, d in enumerate(datasets):
        prof, ev = _json(config.processed_dir(d) / "profile.json"), _json(config.artifacts_dir(d) / "evaluation.json")
        an = _json(config.processed_dir(d) / "analysis.json")
        with cols[k % 3].container(border=True):
            st.markdown(f"### {d.upper()} {'🏷️ labelled' if config.DATASETS[d].labelled else '· unlabelled'}")
            st.write(f"{prof.get('events', 0):,} events · {prof.get('time_span', '')} · "
                     f"{(prof.get('templates_learned') or 0) + (prof.get('templates_new_after_freeze') or 0)} event types")
            if ev.get("kind") == "labelled":
                st.metric("Test F1 (real labels, LightGBM)", ev["detectors"].get("LGBM", {}).get("f1"),
                          help="chronological test split, thresholds frozen on validation")
            elif ev:
                st.metric("Detection rate (SYNTHETIC injection)", ev.get("mean_detection_rate"),
                          f"false positives {ev.get('false_positive_rate')}", delta_color="off")
            tri = (an.get("investigation") or {}).get("triage", [])
            st.caption(f"Agent investigated {len(tri)} anomalies (by {(an.get('investigation') or {}).get('by', '-')}) · "
                       f"critic rounds {an.get('rounds', '-')} · gate {'✅' if an.get('gate', {}).get('passed') else '—'}")

# ---------------- 2. Dataset findings ----------------
elif page.startswith("2"):
    st.title("Findings per dataset")
    ds = st.radio("Dataset", datasets, horizontal=True)
    if st.button(f"Show findings for {ds}", type="primary") or st.session_state.get("shown") == ds:
        st.session_state["shown"] = ds
        prof, an = _json(config.processed_dir(ds) / "profile.json"), _json(config.processed_dir(ds) / "analysis.json")
        fd, ev = _json(config.processed_dir(ds) / "findings.json"), _json(config.artifacts_dir(ds) / "evaluation.json")
        st.info(f"**Log Analysis agent summary** ({an.get('generated_by', '-')}): {an.get('summary', 'not run yet')}")
        for c in an.get("caveats", []):
            st.warning("Critic caveat: " + c)
        t1, t2, t3, t4, t5 = st.tabs(["Exploration", "Error spikes & anomalies", "Early-warning signals",
                                      "Agent investigation", "Evaluation"])
        with t1:
            c = st.columns(5)
            c[0].metric("Events", f"{prof.get('events', 0):,}")
            c[1].metric("Event types", f"{prof.get('templates_learned')} + {prof.get('templates_new_after_freeze')} new")
            c[2].metric("Header split", f"{prof.get('header_split_pct')}%")
            c[3].metric("Components", prof.get("components"))
            c[4].metric("Units", f"{prof.get('unit_type')} {prof.get('window') or ''}")
            units = load(ds, "units.parquet")
            u = units.set_index("start")[["n_lines", "n_error"]].resample("1h" if ds in ("hdfs", "bgl") else "10min").sum() \
                if ds in ("hdfs", "bgl") else units.set_index("start")
            fig = go.Figure()
            fig.add_bar(x=u.index, y=u["n_lines"], name="lines", marker_color="#9ecae1")
            fig.add_scatter(x=u.index, y=u["n_error"], name="error lines", line=dict(color="#d62728"))
            fig.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h"))
            st.plotly_chart(fig, use_container_width=True)
            tt = load(ds, "templates.parquet").sort_values("count", ascending=False).head(10)
            st.markdown("**Key patterns: top event types** (names by the LLM where `named_by = llm`)")
            st.dataframe(tt[["template_id", "name", "category", "count", "text", "named_by"]], hide_index=True,
                         use_container_width=True)
        with t2:
            a = load(ds, "anomalies.parquet").merge(load(ds, "units.parquet")[["unit_id", "split"]], on="unit_id")
            a = a[a["split"] != "train"]
            c = st.columns(3)
            for i, s in enumerate(["High", "Medium", "Low"]):
                c[i].metric(f"{s} (val + test)", int((a["severity"] == s).sum()))
            for r in fd.get("top_anomalies", []):
                x = r["anomaly"]
                with st.expander(f"{x['severity']} · {x['start']} · {', '.join(x['detectors'])}"):
                    st.write(x["reason"])
                    for e in r["evidence"]:
                        if e["kind"] == "log_lines":
                            st.code(e["summary"].replace(" | ", "\n"), language=None)
                        else:
                            st.markdown(f"- **{e['kind']}** `{e['evidence_id']}`: {e['summary'][:300]}")
        with t3:
            st.markdown("Event types that appear far more often **before / inside** High anomalies than in training:")
            for s in fd.get("early_signals", []) or ["none above 3x lift"]:
                st.markdown("⚠️ " + s)
            st.markdown("**Affected components**")
            for s in fd.get("affected_components", []):
                st.markdown("- " + s)
        with t4:
            inv = an.get("investigation") or {}
            st.caption(f"by **{inv.get('by')}** · model `{an.get('model') or LLM}` · "
                       f"{len(inv.get('steps', []))} tool calls · rounds {an.get('rounds')}")
            if inv.get("triage"):
                st.dataframe(pd.DataFrame(inv["triage"]).drop(columns=["reason_by"], errors="ignore"),
                             hide_index=True, use_container_width=True)
            for i, s in enumerate(inv.get("steps", []), 1):
                st.markdown(f"**{i}. `{s['tool']}`** {json.dumps(s['args'])[:100]}")
                st.caption(str(s["result"])[:250])
            with st.expander("Critic history"):
                st.json(an.get("critic_history", []))
        with t5:
            if ev.get("kind") == "labelled":
                st.caption(f"REAL labels · test split {ev['test_units']:,} units · anomaly ratio {ev['anomaly_ratio_test']}")
                rows = {**ev["detectors"], "Ensemble any": ev["ensemble_any"],
                        **({"Ensemble Medium+": ev["ensemble_medium_up"]} if "ensemble_medium_up" in ev else {}),
                        "Ensemble High": ev["ensemble_high"]}
                st.dataframe(pd.DataFrame(rows).T[["precision", "recall", "f1", "mcc", "flagged"]], use_container_width=True)
            elif ev:
                st.warning("SYNTHETIC: no labels. Anomalies injected into untouched test units, scored by frozen detectors.")
                st.dataframe(pd.DataFrame(ev.get("types", {})).T, use_container_width=True)
                st.write(f"False-positive rate on untouched test units: **{ev.get('false_positive_rate')}**")

# ---------------- 3. Try 10 logs ----------------
elif page.startswith("3"):
    st.title("Try 10 logs: watch the agents work")
    st.graphviz_chart(FLOW, use_container_width=True)
    samples = _json(config.ARTIFACTS_DIR / "demo_samples.json")
    c = st.columns([2, 2, 3])
    ds = c[0].selectbox("Dataset", ["auto-detect (Orchestrator decides)"] + datasets)
    kind_label = c[1].radio("Pre-filled example (you can paste any lines instead)",
                            ["lines from a window our detectors flagged", "lines from a quiet training window"],
                            horizontal=False, help="Only fills the text box. The agents are NOT told which one it is.")
    kind = "anomalous" if kind_label.startswith("lines from a window") else "normal"
    ask_llm = c[2].checkbox("Also ask the Parser agent's LLM to propose a header layout for these lines", value=True)
    src = ds if ds in samples else next(iter(samples), None)
    default = "\n".join((samples.get(src, {}) or {}).get(kind, [])[:10]) if src else ""
    text = st.text_area("Log lines (paste or edit, one per line)", default, height=230, key=f"{src}-{kind}")
    if st.button("▶ Run the agents", type="primary"):
        from logpulse.agents.live import run_live
        with st.spinner(f"Running agents with {LLM} ..."):
            res = run_live(text.splitlines()[:10], None if ds.startswith("auto") else ds, ask_parser_llm=ask_llm)
        sev = res["final_severity"] or "normal"
        is_anom = res["final_severity"] is not None and not (res["verdict"] == "downgrade" and res["final_severity"] == "Low")
        (st.error if is_anom else st.success)(
            f"## {'🚨 ANOMALY' if is_anom else '✅ NORMAL'} · severity {sev}")
        st.info(f"**{res['dataset']}** · models say **{res['severity_models'] or 'normal'}** · agent verdict "
                   f"**{res['verdict']}** → final **{sev}** · {res['reason']}")
        icon = {"agent": "🤖", "tool": "🛠️", "gate": "✅"}
        for i, s in enumerate(res["steps"], 1):
            with st.container(border=True):
                st.markdown(f"#### {i}. {icon.get(s['kind'], '')} {s['agent']}  ·  decided by `{s['decided_by']}`  ·  {s['seconds']} s")
                st.markdown(s["summary"])
                d = s["detail"]
                if "candidates" in d:
                    st.caption(f"IN: 10 raw lines → OUT: dataset bundle. Reason: {d['reason']}")
                    st.dataframe(pd.DataFrame(d["candidates"]), hide_index=True)
                elif "rows" in d:
                    st.caption("IN: raw line → OUT: timestamp, component, level, message")
                    st.dataframe(pd.DataFrame(d["rows"]), hide_index=True, use_container_width=True)
                    if d.get("llm_proposal"):
                        st.markdown("**LLM (llama3.2) proposed this layout from the masked lines:**")
                        st.json(d["llm_proposal"], expanded=True)
                elif "events" in d:
                    st.caption("IN: message → OUT: event type (frozen Drain3 template), category, new or known")
                    st.dataframe(pd.DataFrame(d["events"]), hide_index=True, use_container_width=True)
                elif "detectors" in d:
                    st.caption(f"IN: event counts as one unit → OUT: score vs frozen threshold. {d['note']}")
                    st.dataframe(pd.DataFrame(d["detectors"]), hide_index=True, use_container_width=True)
                elif "baseline_comparison" in d:
                    st.caption(f"IN: detector results + baseline comparison → OUT: verdict + reason · model `{d['model']}`")
                    st.json(d["baseline_comparison"], expanded=False)
                    if d["llm_attempts"]:
                        st.markdown("**LLM proposals** (each checked by the Critic):")
                        st.dataframe(pd.DataFrame(d["llm_attempts"]), hide_index=True, use_container_width=True)
                else:
                    st.json(d, expanded=False)

# ---------------- 4. Anomaly explorer ----------------
elif page.startswith("4"):
    ds = st.selectbox("Dataset", datasets)
    st.title(f"{ds}: anomalies")
    an, units = load(ds, "anomalies.parquet"), load(ds, "units.parquet")
    an = an.merge(units[["unit_id", "split"]], on="unit_id", how="left")
    sev = st.multiselect("Severity", ["High", "Medium", "Low"], ["High"])
    an = an[an["severity"].isin(sev) & an["split"].ne("train")]
    st.dataframe(an.assign(detectors=an["detectors"].map(", ".join))[
        ["anomaly_id", "start", "severity", "detectors", "score", "split", "reason"]].head(300),
        hide_index=True, use_container_width=True, height=280)
    pick = st.selectbox("Evidence drawer", an["anomaly_id"].head(300))
    if pick:
        a = an[an["anomaly_id"] == pick].iloc[0]
        st.write(a["reason"])
        ev = load(ds, "evidence.parquet")
        for _, e in ev[ev["evidence_id"].isin(list(a["evidence_ids"]))].iterrows():
            with st.expander(f"{e['kind']} · {e['ref']}", expanded=e["kind"] == "log_lines"):
                st.code(e["summary"].replace(" | ", "\n"), language=None) if e["kind"] == "log_lines" else st.write(e["summary"])
        ex = _json(config.processed_dir(ds) / "explanations.json").get(pick)
        if ex:
            sh = pd.DataFrame(ex["shap"])
            fig = go.Figure(go.Bar(x=sh["value"], y=sh["feature"], orientation="h", marker_color="#d62728"))
            fig.update_layout(height=240, title=f"SHAP ({ex['detector']})", yaxis=dict(autorange="reversed"),
                              margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, use_container_width=True)
            cf = ex["counterfactual"]
            st.info(f"Counterfactual: {cf['feature']} {cf['from_value']} → {cf['to_value']} ⇒ score {cf['new_score']} "
                    f"vs {cf['threshold']}: {'back to normal' if cf['flips_to_normal'] else 'still flagged'}")

# ---------------- 5. Agent trace ----------------
else:
    st.title("Agent trace (LangGraph run, SQLite checkpoint)")
    runs = sorted(config.RUNS_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if runs:
        run = st.selectbox("Run", [p.stem for p in runs])
        tr = pd.read_json(config.RUNS_DIR / f"{run}.jsonl", lines=True)
        dec = tr[tr["event"].isin(["plan", "decision", "verdict", "error"])]
        for _, r in dec.iterrows():
            detail = {k: v for k, v in r.items() if k not in ("ts", "run_id", "node", "event", "dataset")
                      and not (isinstance(v, float) and pd.isna(v))}
            st.markdown(f"`{r['ts']}` **{r['node']}** · {r['dataset'] or ''} · {r['event']}")
            st.json(detail, expanded=False)
        st.dataframe(tr[["ts", "node", "dataset", "event"]], hide_index=True, use_container_width=True)
