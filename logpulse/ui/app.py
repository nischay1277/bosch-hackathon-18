"""LogPulse dashboard (read-only). Run:  streamlit run logpulse/ui/app.py --server.address 127.0.0.1"""
from __future__ import annotations

import json
import time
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


@st.cache_resource(show_spinner=False)
def _live_cache() -> dict:
    """10-log demo results, shared by every browser session of this server (key = lines, dataset, options)."""
    return {}


@st.cache_resource(show_spinner=False)
def _warm_up_llm() -> bool:
    """Load the model into Ollama once when the dashboard starts, so the first demo click has no cold start."""
    import threading

    def _go():
        try:
            from logpulse.agents.llm import get_llm
            llm = get_llm()
            if llm is not None:
                llm.invoke("Reply with OK.")
        except Exception:
            pass                                   # warm-up is best effort; the demo still works without it
    threading.Thread(target=_go, daemon=True).start()
    return True


_warm_up_llm()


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
                lg = ev["detectors"].get("LGBM")
                st.metric("Test F1 (real labels, " + ("LightGBM)" if lg else "all detectors)"),
                          (lg or ev["ensemble_any"]).get("f1"),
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
                tri = pd.DataFrame(inv["triage"])
                st.markdown("**Evaluation ledger: every case the agent investigated, what it said, and whether it was right**")
                if "verdict_correct" in tri and tri["verdict_correct"].notna().any():
                    known = tri[tri["verdict_correct"].notna()]
                    right, n = int(known["verdict_correct"].sum()), len(known)
                    base = int((known["true_label"] == 1).sum())          # "always confirm" baseline
                    c1, c2, c3 = st.columns(3)
                    c1.metric("Agent verdicts right (REAL labels)", f"{right} of {n}", f"{right / n:.0%}")
                    c2.metric("Baseline: always 'confirm'", f"{base} of {n}", f"{base / n:.0%}", delta_color="off")
                    c3.metric("Accepted by the Critic", f"{int(tri['accepted'].sum())} of {len(tri)}")
                    st.caption("Right = confirm/escalate on a truly anomalous unit, or downgrade on a normal one. Labels are "
                               "used only here, for reporting; the agents never see them.")
                else:
                    st.caption("No labels for this dataset, so correctness cannot be measured. The Critic's check of each "
                               "verdict against the facts is shown instead.")
                show = [c for c in ("anomaly_id", "verdict", "accepted", "critic", "old_severity", "final_severity",
                                    "true_label", "verdict_correct", "reason", "gate_blocked") if c in tri]
                st.dataframe(tri[show], hide_index=True, use_container_width=True)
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
    ask_llm = c[2].checkbox("Also ask the Parser agent's LLM to propose a header layout for these lines (+~30 s)",
                            value=False)
    fresh = c[2].checkbox("Run fresh (ignore the cached result for these exact lines)", value=False)
    src = ds if ds in samples else next(iter(samples), None)
    default = "\n".join((samples.get(src, {}) or {}).get(kind, [])[:10]) if src else ""
    key = f"{src}-{kind}"
    if key not in st.session_state:
        st.session_state[key] = default
    ic = st.columns([1, 1, 1, 2])
    inj = "error_burst" if ic[0].button("💉 Inject an error burst") else (
        "new_event" if ic[1].button("💉 Inject a new event type") else None)
    if ic[2].button("↺ Reset lines"):
        st.session_state[key] = default
        st.session_state.pop("inject_note", None)
    ic[3].caption("Judge test: plant an anomaly into these lines (headers kept, the agents are NOT told), then run.")
    if inj:
        import importlib

        import logpulse.agents.live as live_mod
        importlib.reload(live_mod)
        new_lines, note = live_mod.inject(st.session_state[key].splitlines()[:10],
                                          None if ds.startswith("auto") else ds, inj)
        st.session_state[key] = "\n".join(new_lines)
        st.session_state["inject_note"] = (key, note)
    note = st.session_state.get("inject_note")
    if note and note[0] == key:
        st.warning("Injected: " + note[1])
    text = st.text_area("Log lines (paste or edit, one per line)", height=230, key=key)
    if st.button("▶ Run the agents", type="primary"):
        import importlib

        import logpulse.agents.live as live_mod
        importlib.reload(live_mod)                       # always the current code, even on a long-running server
        cache, key = _live_cache(), (text, ds, ask_llm)
        if key in cache and not fresh:
            res, when = cache[key]
            st.caption(f"Result of the run at {when} for these exact lines (cached so the demo is instant). "
                       "Tick 'Run fresh' to run the agents again.")
        else:
            with st.spinner(f"Running the agents with {LLM} ..."):
                res = live_mod.run_live(text.splitlines()[:10], None if ds.startswith("auto") else ds,
                                        ask_parser_llm=ask_llm)
            cache[key] = (res, time.strftime("%H:%M:%S"))
        if LLM != "none (rules path)" and any(s["kind"] == "agent" and s["decided_by"] == "rules" for s in res["steps"]):
            st.info("One agent step used its rules path (the LLM did not answer in time or its answer was rejected). "
                    "That is the designed fallback: the result is still checked by the Critic and the gate.")
        S = {s["agent"]: s for s in res["steps"]}

        def stage(n, title, who, step, inp, out_fn):
            with st.container(border=True):
                st.markdown(f"### Stage {n} · {title}")
                st.caption(f"{who} · decided by `{step['decided_by']}` · {step['seconds']} s")
                st.markdown(step["summary"])
                cin, cout = st.columns(2)
                cin.markdown("**⬅ INPUT**")
                inp(cin)
                cout.markdown("**➡ OUTPUT**")
                out_fn(cout)

        # Stage 0: raw input
        with st.container(border=True):
            st.markdown("### Stage 0 · Raw log lines (input to the system)")
            st.dataframe(pd.DataFrame({"line": range(1, len(text.splitlines()[:10]) + 1),
                                       "raw log line": text.splitlines()[:10]}), hide_index=True, use_container_width=True)
        o = S["Orchestrator agent"]
        stage(1, "Orchestrator agent: which system is this?", "🤖 agent (LLM)", o,
              lambda c: c.write("10 raw lines + how many lines each saved layout can split"),
              lambda c: (c.dataframe(pd.DataFrame(o["detail"]["candidates"]), hide_index=True),
                         c.success(f"route to **{res['dataset']}** — {o['detail']['reason']}")))
        p = S["Parser agent"]
        rows = pd.DataFrame(p["detail"]["rows"])

        def parser_out(c):
            c.dataframe(rows.drop(columns=["raw"], errors="ignore"), hide_index=True, use_container_width=True)
            if p["detail"].get("llm_proposal"):
                c.markdown("LLM (llama3.2) layout proposal for these lines:")
                c.json(p["detail"]["llm_proposal"], expanded=False)
        stage(2, "Parser agent: split header from message", "🤖 agent (LLM proposes, code tests)", p,
              lambda c: c.dataframe(rows[["line", "raw"]], hide_index=True, use_container_width=True), parser_out)
        dr = S["Drain3 template tool"]
        evs = pd.DataFrame(dr["detail"]["events"])
        if evs.empty:
            evs = pd.DataFrame(columns=["line", "message", "template_id", "event", "category", "new_event_type", "level"])
        stage(3, "Drain3: message → event type", "🛠️ tool (frozen templates)", dr,
              lambda c: c.dataframe(evs[["line", "message"]], hide_index=True, use_container_width=True),
              lambda c: c.dataframe(evs[["line", "template_id", "event", "category", "new_event_type"]],
                                    hide_index=True, use_container_width=True))
        de = S["Detector tools (frozen models)"]
        cnt = evs.groupby(["event", "category"]).size().reset_index(name="count").sort_values("count", ascending=False)
        stage(4, "Detectors: is this unusual?", "🛠️ ML models (frozen thresholds)", de,
              lambda c: (c.write("the 10 lines as one unit: event-type counts, error lines, new event types"),
                         c.dataframe(cnt, hide_index=True, use_container_width=True)),
              lambda c: (c.dataframe(pd.DataFrame(de["detail"]["detectors"])[["detector", "score", "threshold", "flag"]],
                                     hide_index=True, use_container_width=True),
                         c.markdown(f"models' severity: **{res['severity_models'] or 'normal'}**")))
        la = S["Log Analysis agent"]
        stage(5, "Log Analysis agent: compare with normal, decide", "🤖 agent (LLM)", la,
              lambda c: c.json(la["detail"]["baseline_comparison"], expanded=True),
              lambda c: (c.markdown(f"proposed verdict **{la['detail']['verdict']}**"), c.write(la["detail"]["reason"]),
                         c.dataframe(pd.DataFrame(la["detail"]["llm_attempts"]), hide_index=True, use_container_width=True)
                         if la["detail"]["llm_attempts"] else c.caption("rules path")))
        cr = S["Critic agent"]
        stage(6, "Critic agent: is the verdict supported by the facts?", "🤖 agent (checks)", cr,
              lambda c: c.write(f"proposal: {la['detail']['verdict']} + the baseline facts"),
              lambda c: c.write(cr["summary"]))
        gt = S["Code gate"]
        stage(7, "Code gate: every number must be a fact", "✅ code", gt,
              lambda c: c.write(la["detail"]["reason"]),
              lambda c: (c.write(gt["summary"]), c.markdown(f"final: **{res['verdict']}** · {res['reason']}")))

        # final categorised output
        st.markdown("## Result")
        is_anom = res["final_severity"] is not None and res["verdict"] != "downgrade"
        (st.error if is_anom else st.success)(
            f"### {'🚨 ANOMALY' if is_anom else '✅ NORMAL'} · severity {res['final_severity'] or 'none'} · "
            f"system {res['dataset']} · flagged by {', '.join(d['detector'] for d in res['detectors'] if d['flag']) or 'no detector'}")
        ecols = ["line", "event", "category", "new_event_type", "level"]
        out = rows[["line", "raw", "ok"]].merge(evs[ecols] if len(evs) else pd.DataFrame(columns=ecols), on="line", how="left")

        def line_class(r):
            if not r["ok"]:
                return "⛔ unparsed (unknown format)"
            if r["level"] in ("ERROR", "FATAL") or r["category"] == "error":
                return "❌ error"
            if pd.notna(r["new_event_type"]) and bool(r["new_event_type"]):
                return "🆕 new event type"
            if pd.notna(r["category"]) and r["category"] != "other":
                return "⚠️ " + str(r["category"])
            return "✅ normal"
        out["line verdict"] = out.apply(line_class, axis=1)
        c1, c2 = st.columns([3, 1])
        c1.markdown("**Every line, categorised**")
        c1.dataframe(out[["line", "line verdict", "event", "category", "raw"]], hide_index=True, use_container_width=True)
        c2.markdown("**Summary**")
        c2.dataframe(out["line verdict"].value_counts().rename_axis("category").reset_index(name="lines"),
                     hide_index=True, use_container_width=True)

# ---------------- 4. Anomaly explorer ----------------
elif page.startswith("4"):
    ds = st.selectbox("Dataset", datasets)
    st.title(f"{ds}: anomalies")
    q = st.text_input("🔎 Verify an evidence ID or anomaly ID (paste it from any finding; read from disk now)", "").strip()
    if q:
        hits = []
        for d in datasets:
            try:
                evd = pd.read_parquet(config.processed_dir(d) / "evidence.parquet")
                m = evd[evd["evidence_id"] == q]
                if m.empty:                       # an anomaly ID -> all of its evidence
                    a = pd.read_parquet(config.processed_dir(d) / "anomalies.parquet", columns=["anomaly_id", "evidence_ids"])
                    r = a[a["anomaly_id"] == q]
                    if len(r):
                        m = evd[evd["evidence_id"].isin(list(r.iloc[0]["evidence_ids"]))]
            except Exception:
                continue
            if len(m):
                hits.append((d, m))
        if not hits:
            st.error(f"`{q}` is not in any dataset's evidence store.")
        for d, m in hits:
            st.success(f"Found in **{d}** (`data/processed/{d}/evidence.parquet`), {len(m)} evidence item(s):")
            for _, e in m.iterrows():
                st.markdown(f"**{e['kind']}** `{e['evidence_id']}` · source `{e['ref']}`")
                if e["kind"] == "log_lines":
                    st.code(str(e["summary"])[:1500], language=None)
                else:
                    st.caption(str(e["summary"])[:500])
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
    st.title("Agent trace: how the agents moved through the graph")
    runs = sorted(config.RUNS_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not runs:
        st.info("Run: python -m logpulse.cli run --dataset all")
        st.stop()
    c = st.columns(2)
    run = c[0].selectbox("Run (thread id)", [p.stem for p in runs])
    tr = pd.read_json(config.RUNS_DIR / f"{run}.jsonl", lines=True)
    tr["dataset"] = tr["dataset"].fillna("")
    for col in ("round", "args", "tool", "issues", "verdict", "detectors", "decided_by", "plan", "result", "reason"):
        if col not in tr:
            tr[col] = None                # older traces lack some fields
    dsets = [d for d in tr["dataset"].unique() if d]
    ds = c[1].selectbox("Dataset", dsets) if dsets else None
    rows = tr[tr["dataset"].isin(["", ds])] if ds else tr

    # 1. the path through the agents, with what each node produced, up to the anomalies
    st.subheader(f"1 · How the agents moved for {ds}: node by node, up to the anomalies")
    out_dir, art = config.processed_dir(ds), config.artifacts_dir(ds)

    def _j(p):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}
    lay, ps = _j(art / "layout.json"), _j(out_dir / "parse_stats.json")
    try:
        n_units = len(pd.read_parquet(out_dir / "units.parquet", columns=["split"]))
        sev = pd.read_parquet(out_dir / "anomalies.parquet", columns=["severity"])["severity"].value_counts()
    except Exception:
        n_units, sev = 0, pd.Series(dtype=int)
    plan = next((r["plan"] for _, r in tr.iterrows() if r["event"] == "plan" and isinstance(r.get("plan"), dict)), {})
    decs = rows[(rows["node"] == "log_analysis") & (rows["event"] == "decision")]
    calls_all = rows[(rows["node"] == "log_analysis") & (rows["event"] == "tool_call")]
    vers = rows[(rows["node"] == "critic") & (rows["event"] == "verdict")]
    m = lay.get("metrics", {})
    # (title, who, output, colour)  blue = agent, orange = tool / model, green = code gate
    path = [("Orchestrator agent", "LLM",
             f"plan: {len(plan.get('datasets', []))} datasets in order; {ds} unit = {plan.get('unit_type', {}).get(ds, '?')}", "#c6dbef"),
            ("Parser agent", "LLM proposes, code tests",
             f"saved layout re-tested: {m.get('split_pct', '?')}% of {m.get('lines_tested', 0):,} lines split "
             f"(origin: {lay.get('decided_by', '?')})", "#c6dbef"),
            ("Drain3 tool", "frozen templates",
             f"{ps.get('lines_read', 0):,} lines → {ps.get('templates_learned', '?')} event types "
             f"(+{ps.get('templates_new_after_freeze', '?')} new after freeze)", "#fdd0a2"),
            ("Units + counts tool", "code", f"{n_units:,} units ({plan.get('unit_type', {}).get(ds, '?')}), "
             "event-type counts per unit", "#fdd0a2")]
    rounds = sorted({int(x) for x in decs["round"].dropna()}) if "round" in decs else []
    for k in rounds or [1]:
        d = decs[decs["round"] == k].iloc[0] if len(decs) else {}
        dets = ", ".join(d.get("detectors") or []) if len(decs) else "?"
        by_k = d.get("decided_by", "?") if len(decs) else "?"
        if by_k in ("code", "rules"):              # a fixed rule, not an agent decision
            path.append((f"Detector plan · round {k}", "code (fixed rule)", f"detectors: {dets}", "#fdd0a2"))
        else:
            path.append((f"Log Analysis agent · round {k}", f"decided by {by_k}", f"chose detectors: {dets}", "#c6dbef"))
        last = k == (rounds[-1] if rounds else 1)
        path.append(("Detectors (ML)", "frozen thresholds",
                     (f"ANOMALIES: {int(sev.sum())} flagged · High {int(sev.get('High', 0))} · Medium "
                      f"{int(sev.get('Medium', 0))} · Low {int(sev.get('Low', 0))}") if last else "flags units → anomalies",
                     "#fdd0a2"))
        nc = int((calls_all["round"] == k).sum()) if "round" in calls_all else 0
        props = calls_all[(calls_all["round"] == k) & (calls_all["tool"] == "propose")] if "round" in calls_all else calls_all.iloc[0:0]
        vc = pd.Series([str(a.get("verdict")).lower() for a in props["args"] if isinstance(a, dict)]).value_counts().to_dict()
        path.append(("Investigation (agent + tools)", "LLM picks each tool call",
                     f"{nc} tool calls; proposals: " + (", ".join(f"{v} {c}" for v, c in vc.items()) or "none"), "#c6dbef"))
        v = vers[vers["round"] == k] if "round" in vers else vers
        vv = v.iloc[0] if len(v) else {}
        issues = (vv.get("issues") or []) if len(v) else []
        path.append((f"Critic agent · round {k}", "checks vs facts",
                     f"{vv.get('verdict', '?') if len(v) else '?'}: {len(issues)} issue(s)"
                     + (f" e.g. {issues[0][:60]}" if issues else ""), "#c6dbef"))
    path.append(("Code gate", "code", "numbers must be facts → findings.json", "#c7e9c0"))

    def esc(s):
        return s.replace('"', "'").replace(chr(10), chr(92) + "n")
    dot = ['digraph G { rankdir=TB; nodesep=0.25; ranksep=0.25; node [shape=box, style="rounded,filled", '
           'fontname=Helvetica, fontsize=10, width=6];']
    for i, (title, who, outp, col) in enumerate(path):
        dot.append(f'n{i} [label="{esc(title + "  (" + who + ")" + chr(10) + "OUT: " + outp)}", fillcolor="{col}"];')
    for i in range(len(path) - 1):
        lab = "revise" if path[i][0].startswith("Critic") and path[i + 1][0].startswith("Log Analysis") else ""
        style = ', color="#d62728", fontcolor="#d62728"' if lab else ""
        dot.append(f'n{i} -> n{i + 1} [label="{lab}"{style}];')
    dot.append("}")
    st.graphviz_chart("\n".join(dot), use_container_width=True)
    st.caption("Blue = agent (decides) · orange = tool / ML model (computes) · green = code gate. A red 'revise' edge "
               "= the Critic sent the work back and the Log Analysis agent ran again. Anomaly counts are from the "
               "latest run of this dataset.")

    # 2. the Parser agent: where the LLM helps in parsing
    st.subheader("2 · Parser agent: where the LLM helps in parsing")
    st.markdown("""
**Job:** turn each raw line into `timestamp · component · level · message`, so Drain3 and the detectors can work.

1. Take 200 lines spread over the first chunk (IPs / hosts masked) → **llama3.2 proposes the header layout**
   (ordered fields + timestamp format) as structured output.
2. Code compiles it into a regex and **tests it on the whole first chunk**: ≥ 99% of lines split, timestamps parse,
   messages not empty, a sane number of components.
3. Fails → the failing lines go back to the LLM (≤ 3 tries). Still failing → the built-in adapter is used.
4. The winning layout is saved to `layout.json`. Every later run **re-tests the saved layout and skips the LLM**
   if it still passes (fast, deterministic, same parse every time).

**Why an LLM here:** the LLM writes the layout **once**; code applies it to millions of lines. A new system's log
format needs no hand-written parser, and the LLM never parses lines itself (slow and not repeatable).
""")
    att = pd.DataFrame(lay.get("attempts", []))
    if len(att):
        st.markdown(f"**What happened for {ds}** (`artifacts/{ds}/layout.json`):")
        st.dataframe(att, hide_index=True, use_container_width=True)
    if lay.get("decided_by") == "builtin":
        st.info(f"Honest note: the saved {ds} layout came from the **built-in adapter**. It was created in the first "
                "run, before the LLM was switched on, and is reused because it still passes the test. Use the button "
                "below to watch the LLM path live on this dataset.")
    try:
        tn = pd.read_parquet(out_dir / "templates.parquet", columns=["text", "name", "named_by", "count"])
        tn = tn[tn["named_by"] == "llm"].sort_values("count", ascending=False).head(6)
        if len(tn):
            st.markdown("**Second LLM job in parsing: naming event types** (top 40 per dataset, cached). "
                        "Drain3 gives a template; the LLM gives it a readable name used in the evidence and the dashboard:")
            st.dataframe(tn.rename(columns={"text": "Drain3 template", "name": "LLM name"}),
                         hide_index=True, use_container_width=True)
    except Exception:
        pass
    if st.button(f"▶ Ask {LLM} to write the {ds} layout now (first 20,000 lines; nothing saved; ~1 min per try, ≤3 tries)"):
        from logpulse.agents.parser_agent import dry_run_llm
        with st.spinner("Parser agent: LLM proposes → code tests → failures fed back (≤3 tries) ..."):
            dr = dry_run_llm(ds)
        if dr.get("error"):
            st.warning(dr["error"])
        else:
            st.dataframe(pd.DataFrame(dr["attempts"]), hide_index=True, use_container_width=True)
            (st.success if dr["passed"] else st.warning)(
                f"LLM layout {'PASSED' if dr['passed'] else 'did NOT pass'} the test on {dr['lines_tested']:,} lines. "
                + ("It would be compared with the built-in one and kept only if it splits more lines."
                   if dr["passed"] else "The Parser agent would fall back to the built-in adapter: code, not the "
                                        "LLM, has the last word."))

    # 2. one agent, step by step
    st.subheader("3 · How an agent works (Log Analysis agent on this dataset)")
    dec = rows[(rows["node"] == "log_analysis") & (rows["event"] == "decision")]
    calls = rows[(rows["node"] == "log_analysis") & (rows["event"] == "tool_call")]
    ver = rows[(rows["node"] == "critic") & (rows["event"] == "verdict")]
    for k, (_, d) in enumerate(dec.iterrows(), 1):
        r_calls = calls[calls["round"] == d.get("round")] if "round" in calls else calls
        with st.container(border=True):
            st.markdown(f"**Round {d.get('round')}**  ·  decided by `{d.get('decided_by')}`")
            st.markdown(f"🧠 **Decide** which detectors to run → `{', '.join(d.get('detectors') or [])}` "
                        f"— {d.get('reason')}")
            if len(r_calls):
                st.markdown(f"🛠️ **Act / observe**: {len(r_calls)} tool calls (the agent chooses each next call)")
                st.dataframe(pd.DataFrame({"#": range(1, len(r_calls) + 1), "tool": r_calls["tool"].values,
                                           "input": [json.dumps(x)[:80] for x in r_calls["args"].values],
                                           "output (from the tool)": [str(x)[:140] for x in r_calls["result"].values]}),
                             hide_index=True, use_container_width=True)
            v = ver[ver["round"] == d.get("round")] if "round" in ver else ver
            if len(v):
                vv = v.iloc[0]
                st.markdown(f"🔍 **Critic**: `{vv.get('verdict')}`")
                for i in (vv.get("issues") or [])[:6]:
                    st.markdown(f"- {i}")
    st.markdown("✅ **Code gate**: every number in the agent's text must exist in the tool facts; otherwise the "
                "rules text is used. Then `findings.json` is written.")

    # 3. checkpoints
    st.subheader("4 · Checkpoints (resume after a crash)")
    n_cp = None
    try:
        import sqlite3
        con = sqlite3.connect(f"file:{config.RUNS_DIR / 'checkpoints.sqlite'}?mode=ro", uri=True)
        n_cp = con.execute("SELECT count(*) FROM checkpoints WHERE thread_id = ?", (run,)).fetchone()[0]
        con.close()
    except Exception:
        pass
    st.markdown(f"""
- After **every node** LangGraph saves the whole run state to `runs/checkpoints.sqlite` under the thread id **`{run}`**
  ({n_cp if n_cp is not None else "n/a"} checkpoints saved for this run).
- If the run stops (crash, laptop sleep, LLM timeout), `python -m logpulse.cli run --thread {run}` **resumes from the
  last finished node** instead of starting over (verified earlier today: run `m2-all` resumed at the BGL parser step).
- Parsing has its own chunk checkpoints: every 200,000 lines a Parquet part + parser state are saved.
""")
    with st.expander("Raw trace (all events)"):
        st.dataframe(rows[["ts", "node", "dataset", "event"]], hide_index=True, use_container_width=True)
