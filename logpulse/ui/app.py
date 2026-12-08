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

st.set_page_config(page_title="LogPulse", page_icon=":material/monitor_heart:", layout="wide",
                   initial_sidebar_state="collapsed")
from logpulse.ui import theme as T  # noqa: E402

T.apply()
LLM = os.environ.get("LLM_MODEL") or "none (rules path)"
LLM_R = os.environ.get("LLM_MODEL_REASONING") or LLM          # bigger model for multi-step agents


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
            for role in ("fast", "reasoning"):        # both models, so neither demo path has a cold start
                llm = get_llm(role)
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
# Top bar and tabs (OpenPath teacher layout). The code below keys each page by its number.
NAV = {"Overview": "0", "Investigate an alert": "6", "Autopilot (on call)": "7", "Ask LogPulse": "8",
       "How it works": "1", "Anomalies": "4", "Systems": "2", "Try 10 logs": "3", "Agent trace": "5"}
TECH_ONLY = {"Anomalies", "Systems", "Try 10 logs", "Agent trace"}     # shown when "Technical detail" is on


def _go(name: str) -> None:
    st.session_state["nav_page"] = name


def _ask_alert(ds: str, aid: str, label: str) -> None:
    """Incident page -> a new chat about this alert (the team chat runs all four specialists on it)."""
    st.session_state["team_alert"] = (ds, aid, label)
    st.session_state["nav_page"] = "Ask LogPulse"


with st.container(key="topbar"):
    from logpulse.agents.llm import ollama_up
    h1, h2, h3 = st.columns([5.5, 4, 1.8], vertical_alignment="center")
    h1.html('<div class="lp-brand">LogPulse <span>for on-call engineers</span></div>'
            f'<div class="lp-sub">Watches {len(datasets)} log systems, spots trouble early and suggests what to do. A person approves every action.</div>')
    TECH = h3.toggle("Technical detail", key="tech", help="Show model names, tests, raw evidence and the deeper pages")
    up = LLM != "none (rules path)" and ollama_up()
    short = lambda m: m.split(":", 1)[-1]  # noqa: E731
    if TECH:
        status = (f'<span class="dot"></span>Local LLM on: <b>{T.esc(short(LLM_R))}</b> reasoning · <b>{T.esc(short(LLM))}</b> fast'
                  if up else '<span class="dot off"></span>LLM off: every agent runs its rules path')
    else:
        status = ('<span class="dot"></span>AI agents on (running on this laptop)' if up
                  else '<span class="dot off"></span>AI off: agents use their built-in rules')
    h2.html(f'<div class="lp-status">{status}<br>Updated {time.strftime("%H:%M:%S")}</div>')
    if TECH and h3.button("Reload data", use_container_width=True):
        st.cache_data.clear()
    pages = [p for p in NAV if TECH or p not in TECH_ONLY]
    if st.session_state.get("nav_page") not in pages:
        st.session_state["nav_page"] = "Overview"
    with st.container(key="nav"):
        choice = st.radio("Page", pages, horizontal=True, label_visibility="collapsed", key="nav_page")
page = NAV[choice] + " · " + choice

FLOW = """digraph G { rankdir=TB; nodesep=0.3; ranksep=0.5; bgcolor="transparent"; node [shape=box, style="rounded,filled", color="#c3cfd1", fontcolor="#18212b", fontname=Helvetica, fontsize=11]; edge [color="#4f5d63", fontcolor="#4f5d63", fontsize=9];
raw [label="Raw logs\\n(.zip / .tar.gz stream)", fillcolor="#e8eff0"];
orch [label="Orchestrator\\nfixed plan (code)\\nLLM only on request", fillcolor="#e1efdf"];
parser [label="Parser agent\\nheader layout\\n(LLM, tested)", fillcolor="#d9ecef"];
drain [label="Drain3 tool\\nfrozen templates", fillcolor="#faf9f6"];
units [label="Units + counts\\nsessions / windows", fillcolor="#faf9f6"];
det [label="Detectors\\nD1 new · D2 mix · D3 spike\\nD5 IForest · LightGBM", fillcolor="#faf9f6"];
ev [label="Evidence tool\\nraw lines · SHAP\\ncounterfactual", fillcolor="#faf9f6"];
la [label="Log Analysis agent\\ninvestigation loop\\n(LLM + tools)", fillcolor="#d9ecef"];
critic [label="Critic agent\\nchecks proposals\\n(≤2 rounds)", fillcolor="#d9ecef"];
gate [label="Code gate\\nnumbers must be facts", fillcolor="#e1efdf"];
out [label="findings.json\\ndashboard", fillcolor="#e8eff0"];
inc [label="Incident response (M3)\\nCorrelation · Prediction · Advisor agents\\n+ human approval", fillcolor="#d9ecef"];
{rank=same; raw; orch; parser; drain; units;} {rank=same; out; gate; critic; la; ev; det;}
raw->orch->parser->drain->units; units->det; det->ev->la->critic->gate->out; out->inc [label="High anomaly"];
critic->la [label="revise", style=dashed, constraint=false]; }"""

COMPONENTS = pd.DataFrame([
    ["Orchestrator", "code (LLM only on request)", "fixed plan", "list of datasets / 10 raw lines", "plan (order, steps) / which system the lines came from", "a fixed procedure needs no LLM; plan check if the LLM is asked"],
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
    ["Correlation agent (M3)", "agent (LLM + tools)", LLM_R, "incident timeline (no future data)", "which event pairs to test; event chain", "Critic: cause first, Granger p<0.01, lift≥1.5; 1 retry"],
    ["Prediction agent (M3)", "agent (LLM + tools)", LLM_R, "risk tool + accepted links", "watch list + escalate?", "Critic: watch ⊂ links/incident; escalation must match risk"],
    ["Advisor agent (M3)", "agent (LLM + RAG)", LLM_R, "incident + chain + risk", "runbook searches, chosen actions", "BM25 abstains; actions ⊂ runbooks; past rejections withheld"],
    ["Human approval (M3)", "human (LangGraph interrupt)", "operator", "proposed actions", "approve / reject + note", "nothing executes; append-only decision log"],
    ["MCP server (M3)", "tool server (stdio JSON-RPC)", "no LLM", "tool name + dataset (+ anomaly id / query)", "same facts as the in-process tools", "read-only; no approve tool; IPs masked; bad ids -> isError"],
], columns=["Component", "Type", "LLM / model", "What goes in", "What comes out", "Guardrail"])

@st.cache_data(ttl=60, show_spinner=False)
def _risk_overview() -> dict:
    from logpulse.agents.chat import risk_overview
    return risk_overview()


def _jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def _measured(kind: str | None) -> str:
    k = str(kind or "")
    if "NOT validated" in k:
        return "unsupervised trend, not validated"
    if "supervised" in k:
        return "validated on real labels"
    return "no time-based risk (sessions)" if "session" in k else k


# ---------------- 0. Overview ----------------
if page.startswith("0"):
    ro = _risk_overview()
    rows = ro["systems"]
    decs = _jsonl(config.RUNS_DIR / "decisions.jsonl")
    runs = _jsonl(config.RUNS_DIR / "incident_threads.jsonl")
    urgent = [r for r in rows if r["risk_band_now"] in ("Incident now", "High")]
    busy = [r for r in rows if r not in urgent and (r["vs_usual"] or 0) > 1.2]   # 20% above that system's usual day
    if urgent:
        head = (f"{len(urgent)} of {len(rows)} systems need attention: "
                + ", ".join(f"{T.NAME[r['system']][0]} ({T.PLAIN_BAND[r['risk_band_now']].lower()})" for r in urgent) + ".")
    else:
        head = f"All {len(rows)} systems look normal right now."
    sub = (f"{len(busy)} more {'is' if len(busy) == 1 else 'are'} busier than usual: "
           + ", ".join(T.NAME[r["system"]][0] for r in busy) + "." if busy else "No other system is busier than usual.")
    st.html(f'<div class="headline">{T.esc(head)}</div><div class="headline-sub">{T.esc(sub)} '
            "AI agents investigate every serious alert and suggest what to do. A person approves every action.</div>")
    b1, b2 = st.columns([1.3, 4], vertical_alignment="center")
    b1.button("Investigate an alert", type="primary", use_container_width=True, on_click=_go, args=("Investigate an alert",))
    b2.caption("The agents explain what happened, what may happen next and what to do, in about a minute.")
    cards = []
    for r in rows:
        name, what = T.NAME.get(r["system"], (r["system"], ""))
        usual = r["high_per_day_usual"]
        cards.append(f'<div class="card"><div class="name">{T.esc(name)}</div><div class="what">{T.esc(what)}</div>'
                     f'<div class="state">{T.plain_band_html(r["risk_band_now"])}</div>'
                     f'<div class="line">{r["high_anomalies_last_day_of_log"]:,} serious alerts in the last day '
                     f'<span class="muted">({"usually " + format(usual, ",") + " a day" if usual >= 0.1 else "usually almost none"})</span></div>'
                     f'<div class="how">{T.esc(T.measured_plain(r["risk_kind"]))}</div></div>')
    st.html('<div class="cards">' + "".join(cards) + "</div>")
    with st.container(key="box_feed"):
        st.markdown("#### What the agents did recently")
        items = []
        for r in runs:
            nm = T.NAME.get(r["dataset"], (r["dataset"],))[0]
            how = ("<span class='w-warn'>actions waiting for approval</span>" if r.get("waiting")
                   else "<span class='w-good'>nothing needed</span>")
            extra = f" · {T.esc(r['anomaly_id'])} · {T.esc(r.get('model', ''))}" if TECH else ""
            items.append((r["at"], f"Investigated a serious alert on <b>{T.esc(nm)}</b>: {how}{extra}"))
        for d in decs:
            nm = T.NAME.get(d["dataset"], (d["dataset"],))[0]
            cls, word = ("w-good", "approved") if d["decision"] == "approve" else ("w-bad", "rejected")
            items.append((d["at"], f"A person <span class='{cls}'>{word}</span> “{T.esc(str(d.get('action', ''))[:70])}” "
                                   f"on <b>{T.esc(nm)}</b>"))
        items.sort(key=lambda x: x[0], reverse=True)
        if items:
            st.html("<ul class='feed'>" + "".join(f"<li><time>{T.esc(a[5:16].replace('T', ' '))}</time><span>{t}</span></li>"
                                                  for a, t in items[:8]) + "</ul>")
        else:
            T.empty("Nothing yet. Press “Investigate an alert” to start one.")
    if TECH:
        st.markdown("#### Technical detail")
        n_lab = sum(config.DATASETS[d].labelled for d in datasets)
        T.figs([(str(len(datasets)), f"log systems watched · {n_lab} with real labels", ""),
                (f"{len(urgent) + len(busy)} of {len(rows)}", "systems at risk or 20% busier than usual", "warn" if busy or urgent else "good"),
                (rows[0]["system"].upper(), f"most at risk now · band {rows[0]['risk_band_now']}", "bad" if urgent else "warn"),
                (str(len(decs)), "actions approved or rejected by a human", "good" if decs else "")])
        with st.container(key="box_risk"):
            body = "".join(f"<tr><td><b>{T.esc(r['system'])}</b></td><td>{T.band_html(r['risk_band_now'])}</td>"
                           f"<td class='num'>{r['high_anomalies_last_day_of_log']}</td><td class='num'>{r['high_per_day_usual']}</td>"
                           f"<td class='num'>{r['vs_usual']}</td><td class='small'>{T.esc(r['risk_kind'])}</td></tr>" for r in rows)
            st.html("<table class='rows'><tr><th>System</th><th>Risk band</th><th>High, last day</th><th>Usual per day</th>"
                    "<th>vs usual</th><th>Risk kind</th></tr>" + body + "</table>")
            st.caption(ro["note"][0].upper() + ro["note"][1:] + ".")
        cols = st.columns(3)
        for k, d in enumerate(datasets):
            prof, ev = _json(config.processed_dir(d) / "profile.json"), _json(config.artifacts_dir(d) / "evaluation.json")
            an = _json(config.processed_dir(d) / "analysis.json")
            with cols[k % 3].container(key=f"box_sys_{d}"):
                st.markdown(f"**{d.upper()}** · " + ("real labels" if config.DATASETS[d].labelled else "unlabelled"))
                st.caption(f"{prof.get('events', 0):,} events · {prof.get('time_span', '')} · "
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
                st.caption(f"Log Analysis agent opened {len(tri)} anomalies (by {(an.get('investigation') or {}).get('by', '-')}) · "
                           f"critic rounds {an.get('rounds', '-')} · gate {'passed' if an.get('gate', {}).get('passed') else 'not run'}")

# ---------------- 1. How it works ----------------
elif page.startswith("1"):
    st.title("How LogPulse works")
    st.html('<div class="stepper">'
            '<div class="step done"><b>1 · Read</b>Reads the log files of 6 systems as they are written.</div>'
            '<div class="step done"><b>2 · Spot</b>Learns what normal looks like and flags anything unusual.</div>'
            '<div class="step done"><b>3 · Investigate</b>Three AI agents find what led to it, what may come next, '
            'and what to do.</div>'
            '<div class="step done"><b>4 · Check</b>A checker rejects any claim the data does not support.</div>'
            '<div class="step you"><b>5 · You decide</b>Nothing is done until a person approves it.</div></div>')
    pj = _json(config.artifacts_dir("bgl") / "predictor.json")
    trust = ["Every number on screen is computed from the logs by code, never written by the AI.",
             "Actions come only from our runbooks; when no runbook fits, LogPulse says so instead of guessing.",
             "When you reject an action, LogPulse remembers and does not suggest it again for a similar incident."]
    if pj:
        h = pj["horizons"][str(pj["default_horizon_min"])]
        lt = h["lead_time_test"]
        trust.insert(0, f"Tested on real incidents (BGL supercomputer, data it never trained on): it warned before "
                        f"{lt['warned_before']} of {lt['onsets']} incidents, typically {lt['lead_minutes_median']:.0f} minutes ahead. "
                        f"When it says “High risk”, an incident follows within {pj['default_horizon_min']} minutes "
                        f"{h['test']['precision_high']:.0%} of the time, against {h['test']['base_rate']:.0%} at a random moment.")
    with st.container(key="box_trust"):
        st.markdown("#### Why you can trust it")
        st.html('<div class="plain"><ul>' + "".join(f"<li>{T.esc(x)}</li>" for x in trust) + "</ul></div>")
    if TECH:
        st.markdown("#### Technical detail")
        st.caption(T.GV_LEGEND)
        st.graphviz_chart(FLOW, use_container_width=True)
        st.markdown(f"**LLMs (local, Ollama):** `{LLM_R}` for the reasoning agents · `{LLM}` for fast steps. "
                    "**Models and tools:** Drain3 · robust z-score · cosine distance · IsolationForest · LightGBM (HDFS/BGL) · "
                    "SHAP · Granger test · BM25.")
        st.subheader("Every component: what goes in, what comes out")
        st.dataframe(COMPONENTS, hide_index=True, use_container_width=True)
        st.subheader("MCP server: the same tools for any MCP client")
        from logpulse.mcp.server import TOOLS as MCP_TOOLS
        st.dataframe(pd.DataFrame([{"tool": t["name"], "what it does": t["description"],
                                    "arguments": ", ".join(t["inputSchema"]["properties"]) or "-"} for t in MCP_TOOLS]),
                     hide_index=True, use_container_width=True)
        st.caption("stdio, JSON-RPC 2.0, written on the protocol (no extra package). Read-only; no tool can approve "
                   "an action; IPs and hostnames are masked in every result. The Orchestrator agent calls its tools "
                   "through it when LOGPULSE_TOOLS=mcp.")
        st.code('{"mcpServers": {"logpulse": {"command": "<repo>/.venv/Scripts/python.exe",\n'
                '                             "args": ["<repo>/logpulse/mcp/server.py"]}}}', language="json")
    else:
        st.caption("Turn on “Technical detail” (top right) for the full architecture, models and tests.")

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
            fig.add_bar(x=u.index, y=u["n_lines"], name="lines", marker_color="#a9cbd1")
            fig.add_scatter(x=u.index, y=u["n_error"], name="error lines", line=dict(color="#9b2335"))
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
                st.markdown(":orange[**early signal**] " + s)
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
    inj = "error_burst" if ic[0].button("Inject an error burst") else (
        "new_event" if ic[1].button("Inject a new event type") else None)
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
    if st.button("Run the agents", type="primary"):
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
            with st.container(key=f"box_stage_{n}"):
                st.markdown(f"### Stage {n} · {title}")
                st.caption(f"{who} · decided by `{step['decided_by']}` · {step['seconds']} s")
                st.markdown(step["summary"])
                cin, cout = st.columns(2)
                cin.markdown("**INPUT**")
                inp(cin)
                cout.markdown("**OUTPUT**")
                out_fn(cout)

        # Stage 0: raw input
        with st.container(key="box_stage_raw"):
            st.markdown("### Stage 0 · Raw log lines (input to the system)")
            st.dataframe(pd.DataFrame({"line": range(1, len(text.splitlines()[:10]) + 1),
                                       "raw log line": text.splitlines()[:10]}), hide_index=True, use_container_width=True)
        o = S["Orchestrator agent"]
        stage(1, "Orchestrator agent: which system is this?", "agent (LLM)", o,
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
        stage(2, "Parser agent: split header from message", "agent (LLM proposes, code tests)", p,
              lambda c: c.dataframe(rows[["line", "raw"]], hide_index=True, use_container_width=True), parser_out)
        dr = S["Drain3 template tool"]
        evs = pd.DataFrame(dr["detail"]["events"])
        if evs.empty:
            evs = pd.DataFrame(columns=["line", "message", "template_id", "event", "category", "new_event_type", "level"])
        stage(3, "Drain3: message → event type", "tool (frozen templates)", dr,
              lambda c: c.dataframe(evs[["line", "message"]], hide_index=True, use_container_width=True),
              lambda c: c.dataframe(evs[["line", "template_id", "event", "category", "new_event_type"]],
                                    hide_index=True, use_container_width=True))
        de = S["Detector tools (frozen models)"]
        cnt = evs.groupby(["event", "category"]).size().reset_index(name="count").sort_values("count", ascending=False)
        stage(4, "Detectors: is this unusual?", "ML models (frozen thresholds)", de,
              lambda c: (c.write("the 10 lines as one unit: event-type counts, error lines, new event types"),
                         c.dataframe(cnt, hide_index=True, use_container_width=True)),
              lambda c: (c.dataframe(pd.DataFrame(de["detail"]["detectors"])[["detector", "score", "threshold", "flag"]],
                                     hide_index=True, use_container_width=True),
                         c.markdown(f"models' severity: **{res['severity_models'] or 'normal'}**")))
        la = S["Log Analysis agent"]
        stage(5, "Log Analysis agent: compare with normal, decide", "agent (LLM)", la,
              lambda c: c.json(la["detail"]["baseline_comparison"], expanded=True),
              lambda c: (c.markdown(f"proposed verdict **{la['detail']['verdict']}**"), c.write(la["detail"]["reason"]),
                         c.dataframe(pd.DataFrame(la["detail"]["llm_attempts"]), hide_index=True, use_container_width=True)
                         if la["detail"]["llm_attempts"] else c.caption("rules path")))
        cr = S["Critic agent"]
        stage(6, "Critic agent: is the verdict supported by the facts?", "agent (checks)", cr,
              lambda c: c.write(f"proposal: {la['detail']['verdict']} + the baseline facts"),
              lambda c: c.write(cr["summary"]))
        gt = S["Code gate"]
        stage(7, "Code gate: every number must be a fact", "code", gt,
              lambda c: c.write(la["detail"]["reason"]),
              lambda c: (c.write(gt["summary"]), c.markdown(f"final: **{res['verdict']}** · {res['reason']}")))

        # final categorised output
        st.markdown("## Result")
        is_anom = res["final_severity"] is not None and res["verdict"] != "downgrade"
        (st.error if is_anom else st.success)(
            f"### {'Anomaly' if is_anom else 'Normal'} · severity {res['final_severity'] or 'none'} · "
            f"system {res['dataset']} · flagged by {', '.join(d['detector'] for d in res['detectors'] if d['flag']) or 'no detector'}")
        ecols = ["line", "event", "category", "new_event_type", "level"]
        out = rows[["line", "raw", "ok"]].merge(evs[ecols] if len(evs) else pd.DataFrame(columns=ecols), on="line", how="left")

        def line_class(r):
            if not r["ok"]:
                return "unparsed (unknown format)"
            if r["level"] in ("ERROR", "FATAL") or r["category"] == "error":
                return "error"
            if pd.notna(r["new_event_type"]) and bool(r["new_event_type"]):
                return "new event type"
            if pd.notna(r["category"]) and r["category"] != "other":
                return str(r["category"])
            return "normal"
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
    q = st.text_input("Verify an evidence ID or anomaly ID (paste it from any finding; read from disk now)", "").strip()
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
            fig = go.Figure(go.Bar(x=sh["value"], y=sh["feature"], orientation="h", marker_color="#9b2335"))
            fig.update_layout(height=240, title=f"SHAP ({ex['detector']})", yaxis=dict(autorange="reversed"),
                              margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, use_container_width=True)
            cf = ex["counterfactual"]
            st.info(f"Counterfactual: {cf['feature']} {cf['from_value']} → {cf['to_value']} ⇒ score {cf['new_score']} "
                    f"vs {cf['threshold']}: {'back to normal' if cf['flips_to_normal'] else 'still flagged'}")

# ---------------- 5. Agent trace ----------------
elif page.startswith("5"):
    st.title("Agent trace: how the agents moved through the graph")
    def _is_trace(p):                                   # agent traces only: their rows carry an "event" field
        with open(p, encoding="utf-8") as fh:
            return '"event"' in fh.readline()

    runs = sorted((p for p in config.RUNS_DIR.glob("*.jsonl") if _is_trace(p)),
                  key=lambda p: p.stat().st_mtime, reverse=True)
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
    path = [("Orchestrator", "LLM" if plan.get("made_by") == "llm" else "code (fixed plan)",
             f"plan: {len(plan.get('datasets', []))} datasets in order; {ds} unit = {plan.get('unit_type', {}).get(ds, '?')}",
             "#c6dbef" if plan.get("made_by") == "llm" else "#c7e9c0"),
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
            path.append((f"Detector plan · round {k}", "code (fixed rule)", f"detectors: {dets}", "#faf9f6"))
        else:
            path.append((f"Log Analysis agent · round {k}", f"decided by {by_k}", f"chose detectors: {dets}", "#d9ecef"))
        last = k == (rounds[-1] if rounds else 1)
        path.append(("Detectors (ML)", "frozen thresholds",
                     (f"ANOMALIES: {int(sev.sum())} flagged · High {int(sev.get('High', 0))} · Medium "
                      f"{int(sev.get('Medium', 0))} · Low {int(sev.get('Low', 0))}") if last else "flags units → anomalies",
                     "#faf9f6"))
        nc = int((calls_all["round"] == k).sum()) if "round" in calls_all else 0
        props = calls_all[(calls_all["round"] == k) & (calls_all["tool"] == "propose")] if "round" in calls_all else calls_all.iloc[0:0]
        vc = pd.Series([str(a.get("verdict")).lower() for a in props["args"] if isinstance(a, dict)]).value_counts().to_dict()
        path.append(("Investigation (agent + tools)", "LLM picks each tool call",
                     f"{nc} tool calls; proposals: " + (", ".join(f"{v} {c}" for v, c in vc.items()) or "none"), "#d9ecef"))
        v = vers[vers["round"] == k] if "round" in vers else vers
        vv = v.iloc[0] if len(v) else {}
        issues = (vv.get("issues") or []) if len(v) else []
        path.append((f"Critic agent · round {k}", "checks vs facts",
                     f"{vv.get('verdict', '?') if len(v) else '?'}: {len(issues)} issue(s)"
                     + (f" e.g. {issues[0][:60]}" if issues else ""), "#d9ecef"))
    path.append(("Code gate", "code", "numbers must be facts → findings.json", "#e1efdf"))

    def esc(s):
        return s.replace('"', "'").replace(chr(10), chr(92) + "n")
    dot = ['digraph G { rankdir=TB; nodesep=0.25; ranksep=0.25; bgcolor="transparent"; edge [color="#4f5d63"]; node [shape=box, style="rounded,filled", color="#c3cfd1", fontcolor="#18212b", '
           'fontname=Helvetica, fontsize=10, width=6];']
    for i, (title, who, outp, col) in enumerate(path):
        dot.append(f'n{i} [label="{esc(title + "  (" + who + ")" + chr(10) + "OUT: " + outp)}", fillcolor="{col}"];')
    for i in range(len(path) - 1):
        lab = "revise" if path[i][0].startswith("Critic") and path[i + 1][0].startswith("Log Analysis") else ""
        style = ', color="#9b2335", fontcolor="#9b2335"' if lab else ""
        dot.append(f'n{i} -> n{i + 1} [label="{lab}"{style}];')
    dot.append("}")
    st.graphviz_chart("\n".join(dot), use_container_width=True)
    st.caption("Teal = agent (decides) · white = tool / ML model (computes) · green = code gate. A red 'revise' edge "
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
    if st.button(f"Ask {LLM} to write the {ds} layout now (first 20,000 lines; nothing saved; ~1 min per try, ≤3 tries)"):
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
        with st.container(key=f"box_round_{k}"):
            st.markdown(f"**Round {d.get('round')}**  ·  decided by `{d.get('decided_by')}`")
            st.markdown(f"**Decide** which detectors to run → `{', '.join(d.get('detectors') or [])}` "
                        f"— {d.get('reason')}")
            if len(r_calls):
                st.markdown(f"**Act / observe**: {len(r_calls)} tool calls (the agent chooses each next call)")
                st.dataframe(pd.DataFrame({"#": range(1, len(r_calls) + 1), "tool": r_calls["tool"].values,
                                           "input": [json.dumps(x)[:80] for x in r_calls["args"].values],
                                           "output (from the tool)": [str(x)[:140] for x in r_calls["result"].values]}),
                             hide_index=True, use_container_width=True)
            v = ver[ver["round"] == d.get("round")] if "round" in ver else ver
            if len(v):
                vv = v.iloc[0]
                st.markdown(f"**Critic**: `{vv.get('verdict')}`")
                for i in (vv.get("issues") or [])[:6]:
                    st.markdown(f"- {i}")
    st.markdown("**Code gate**: every number in the agent's text must exist in the tool facts; otherwise the "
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

# ---------------- 6. Incident response (Milestone 3) ----------------
elif page.startswith("6"):
    st.title("Investigate an alert")
    st.caption("Three AI agents work one after another: the first finds what led to the alert, the second says what may "
               "happen next, the third picks actions from our runbooks. A checker reviews each step. Nothing is done "
               "until you approve it.")
    INC_FLOW = """digraph G { rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", color="#c3cfd1", fontcolor="#18212b", fontname=Helvetica, fontsize=10]; edge [color="#4f5d63", fontcolor="#4f5d63", fontsize=9];
    a [label="Anomaly\\n(from detectors)", fillcolor="#e8eff0"]; tl [label="Timeline tool\\n(no future data)", fillcolor="#faf9f6"];
    ca [label="Correlation agent\\npicks pairs to test", fillcolor="#d9ecef"]; ll [label="Lagged-link tool\\nGranger + lift", fillcolor="#faf9f6"];
    c1 [label="Critic\\ncause first, p<0.01,\\nlift≥1.5", fillcolor="#e1efdf"];
    rk [label="Risk tool\\n(validated on BGL)", fillcolor="#faf9f6"]; pa [label="Prediction agent\\nwatch list + escalate?", fillcolor="#d9ecef"];
    c2 [label="Critic\\nwatch ⊂ links/incident\\nescalation vs risk", fillcolor="#e1efdf"]; r [label="Route\\n(code)", shape=diamond, fillcolor="#e1efdf"];
    aa [label="Advisor agent\\nwrites searches,\\npicks actions", fillcolor="#d9ecef"]; rb [label="Runbook search\\nBM25, abstains", fillcolor="#faf9f6"];
    mem [label="Feedback memory\\npast decisions", fillcolor="#faf9f6"]; c3 [label="Critic\\nactions ⊂ runbooks", fillcolor="#e1efdf"];
    h [label="Human approval\\n(LangGraph interrupt)", fillcolor="#fbefd2"]; log [label="decisions.jsonl\\n(append-only)", fillcolor="#e8eff0"];
    w [label="Keep watching", fillcolor="#e8eff0"];
    a->tl->ca->ll->c1->pa; c1->ca [label="reasons, 1 retry", style=dashed]; rk->pa; pa->c2->r; r->aa [label="escalate / High"]; r->w [label="else"];
    aa->rb->aa; mem->aa; aa->c3->h->log; log->mem [style=dashed, label="recalled next time"]; }"""
    if TECH:
        st.graphviz_chart(INC_FLOW, use_container_width=True)
    tab_run, tab_eval = st.tabs(["Investigate", "How well does it work?"])
    with tab_run:
        from logpulse.agents.incident import load_run, previous_runs, resume_incident, stream_incident
        from logpulse.xai.causal import next_appearance
        c1, c2 = st.columns([1, 3])
        ds = c1.selectbox("System", [d for d in ["openssh", "bgl", "hdfs", "proxifier", "healthapp", "windows"] if d in datasets],
                          format_func=lambda d: f"{T.NAME[d][0]} · {T.NAME[d][1]}", key="inc_ds")
        an = load(ds, "anomalies.parquet")
        un = load(ds, "units.parquet")[["unit_id", "split"]]
        pool = an.merge(un, on="unit_id")
        hi = pool[pool["severity"] == "High"]
        pool = (hi if len(hi) else pool).sort_values("start")
        pool = pool.iloc[::max(1, len(pool) // 80)].head(80)          # spread over the whole log, at most 80
        if TECH:
            labels = {r.anomaly_id: f"{r.anomaly_id} · {r.start} · {r.severity} · {r.split} · {str(r.reason)[:70]}" for r in pool.itertuples()}
        else:
            labels = {r.anomaly_id: f"{pd.Timestamp(r.start):%d %b %Y, %H:%M} · {T.plain_reason(r.reason)}" for r in pool.itertuples()}
        demo = {"openssh": "A-bd751967d5c3e51c"}.get(ds)
        keys = list(labels)
        aid = c2.selectbox("Incident (High anomalies; split shown — agents never use labels)" if TECH else "Serious alert",
                           keys, format_func=labels.get, index=keys.index(demo) if demo in keys else 0)
        use_llm = (st.checkbox("LLM agents", value=LLM != "none (rules path)", help=f"{LLM_R}. Off = every agent uses its rules path")
                   if TECH else LLM != "none (rules path)")
        bcol = st.columns([1.2, 1.6, 3])
        go = bcol[0].button("Investigate this alert", type="primary")
        bcol[1].button("Ask about this alert in the chat", on_click=_ask_alert, args=(ds, aid, labels.get(aid, aid)),
                       help="Opens a new chat about this alert: the supervisor sends all four specialists, then you can ask follow-ups")
        if go:
            with st.status("The agents are working. Each step appears as it finishes (about a minute).", expanded=True) as box:
                for kind, x in stream_incident(ds, aid, use_llm=use_llm):
                    if kind == "step":
                        if TECH:
                            box.write(f"{T.KIND_MD.get(x['kind'], '')} **{x['name']}** ({x['by']}, {x['seconds']} s): {x['summary'][:220]}")
                        elif x["kind"] == "agent" and x["name"] != "Critic":
                            box.write(f"**{x['name']}** finished: {x['summary'][:160]}")
                        elif x["name"] == "Critic":
                            box.write(f":green[**Checker**] {x['summary'][:120]}")
                    else:
                        tid, stt, waiting = x
                box.update(label="Done. Your decision is needed below." if waiting else "Done.", state="complete", expanded=False)
            st.session_state["inc"] = {"tid": tid, "state": stt, "waiting": waiting, "reveal": None}
        prev = previous_runs(ds, aid)
        if prev and TECH:
            r1, r2 = st.columns([3, 1])
            lab = {p["thread_id"]: f"{p['at']} · {p['model']} · {'waiting for approval' if p['waiting'] else 'finished'}" for p in prev[:10]}
            pick = r1.selectbox("Or re-open an earlier run of this incident (from its SQLite checkpoint)", list(lab), format_func=lab.get)
            if r2.button("Re-open"):
                stt, waiting = load_run(pick)
                if stt:
                    st.session_state["inc"] = {"tid": pick, "state": stt, "waiting": waiting, "reveal": None,
                                               "reopened": lab[pick]}
        inc = st.session_state.get("inc")
        if inc and inc.get("reopened") and inc["state"].get("anomaly_id") == aid:
            st.info(f"Re-opened from checkpoint: run of {inc['reopened']}. Approvals still resume the same graph.")
        if inc and inc["state"].get("anomaly_id") == aid:
            s = inc["state"]
            tl = s["timeline"]
            ev_by = {e["event_id"]: e for e in tl["events"]}
            nm = lambda i: ev_by.get(i, {}).get("name", i)  # noqa: E731
            names = {stp["name"] for stp in s["steps"]}
            advised = s.get("route") == "advise"
            decided = not inc["waiting"] and s.get("decisions") is not None
            # progress in plain words
            st.html('<div class="stepper">'
                    f'<div class="step done"><b>Done</b>Collected the events around the alert</div>'
                    f'<div class="step {"done" if "Correlation agent" in names else ""}"><b>Done</b>Correlation agent linked what came first</div>'
                    f'<div class="step {"done" if "Prediction agent" in names else ""}"><b>Done</b>Prediction agent said what may come next</div>'
                    + (f'<div class="step done"><b>Done</b>Advisor agent picked actions from the runbooks</div>' if advised
                       else '<div class="step"><b>Not needed</b>No actions: LogPulse keeps watching</div>')
                    + (f'<div class="step done"><b>Done</b>You decided</div>' if decided else
                       f'<div class="step you"><b>Your turn</b>Approve or reject the actions below</div>' if advised and inc["waiting"]
                       else '<div class="step"><b>-</b>Nothing to approve</div>')
                    + "</div>")
            a = tl["anomaly"]
            left, right = st.columns(2)
            with left.container(key="box_story_what"):
                st.markdown("#### What happened")
                top = sorted(tl["events"], key=lambda e: -(e["during"] / ((e.get("expected_during") or 0) + 1)))[:3]
                lines = []
                for e in top:
                    exp = e.get("expected_during")
                    usual = f" (about {exp:,.0f} expected)" if exp is not None else ""
                    new = " · <span class='w-warn'>never seen before</span>" if e.get("new_type") else ""
                    lines.append(f"<li><b>{T.esc(e['name'])}</b>: {e['during']:,} times{usual}{new}</li>")
                st.html(f'<div class="plain">From {pd.Timestamp(a["start"]):%d %b %Y, %H:%M} to {pd.Timestamp(a["end"]):%H:%M}, '
                        f'the {T.esc(T.NAME[ds][1])} showed {T.esc(T.plain_reason(a["reason"]))}. The most unusual messages:'
                        f'<ul>{"".join(lines)}</ul></div>')
            with right.container(key="box_story_how"):
                st.markdown("#### How it unfolded")
                chain = s.get("chain", [])
                if chain:
                    items = [f"<li><b>{T.esc(nm(l['cause']))}</b> came first; <b>{T.esc(nm(l['effect']))}</b> followed about "
                             f"{l['lag_min']} min later. In the week before, this order happened {l['lift']}× more often "
                             "than by chance.</li>" for l in chain[:3]]
                    st.html(f'<div class="plain"><ul>{"".join(items)}</ul></div>')
                else:
                    st.html('<div class="plain">No reliable order between the events was found, so the agents do not claim '
                            "what led to what.</div>")
                if s.get("together"):
                    st.caption("Started in the same second, as one burst: "
                               + " · ".join(", ".join(nm(x) for x in g) for g in s["together"]))
                st.caption("“Came first” means it happened earlier and helps predict the next one. It is not proof of cause.")
            left, right = st.columns(2)
            with left.container(key="box_story_next"):
                st.markdown("#### What to expect next")
                rk = s.get("risk", {})
                band = rk.get("band", "n/a")
                soon = {"Incident now": "an incident is in progress", "High": "high", "Medium": "some", "Low": "low"}.get(band, "no forecast")
                st.html(f'<div class="plain">Risk of more trouble soon: <span class="{T.BAND_CLS.get(band, "muted")}">{soon}</span> '
                        f'<span class="small">({T.esc(T.measured_plain(rk.get("kind")))})</span></div>')
                if s.get("watch"):
                    first = {}
                    for w in s["watch"]:                     # same message name can come from two event types
                        first.setdefault(w["name"], w)
                    w_items = "".join(f"<li><b>{T.esc(w['name'])}</b> within {w['within_min']} min</li>" for w in first.values())
                    st.html(f'<div class="plain">The Prediction agent says to watch for:<ul>{w_items}</ul></div>')
                    if st.button("Check this forecast against what really happened"):
                        rows = []
                        for w in s["watch"]:
                            r = next_appearance(ds, w["event_id"], tl["anomaly"]["end"], int(w["within_min"]), s["where"])
                            rows.append({"event_id": w["event_id"], "name": w["name"], "within_min": w["within_min"],
                                         "appeared": "yes" if r["appeared"] else "no", "first_at": r["first_at"],
                                         "base_rate (any window this long, 72 h before)": r["base_rate"]})
                        inc["reveal"] = rows
                    if inc.get("reveal"):
                        rv = inc["reveal"]
                        hit = sum(r["appeared"] == "yes" for r in rv)
                        st.html('<div class="plain">' + f"<b>{hit} of {len(rv)}</b> came true. The agents never saw this part of the log."
                                + "<ul>" + "".join(
                                    f"<li>{T.esc(r['name'])}: " + (f"<span class='w-good'>appeared</span> at {T.esc(str(r['first_at'])[11:16])}"
                                                                    if r["appeared"] == "yes" else "<span class='w-bad'>did not appear</span>")
                                    + f" <span class='small'>(by chance: {(r['base_rate (any window this long, 72 h before)'] or 0):.0%})</span></li>"
                                    for r in rv) + "</ul></div>")
                else:
                    st.html('<div class="plain">Nothing specific to watch for.</div>')
            with right.container(key="box_story_do"):
                st.markdown("#### What we recommend")
                if not advised:
                    st.html('<div class="plain">No action needed now. The risk is low and nothing is escalating; '
                            "LogPulse keeps watching.</div>")
                else:
                    if s.get("summary"):
                        st.html(f'<div class="plain">{T.esc(s["summary"])}</div>')
                    for w in s.get("withheld", []):
                        st.html(f'<div class="plain small">Not suggested again: “{T.esc(w["action"])}”. '
                                f"{T.esc(w['why_withheld'])}.</div>")
                    props = s.get("proposals", [])
                    if not props:
                        st.html('<div class="plain">No runbook fits this alert well enough, so LogPulse does not guess an '
                                "action. A person should look at it.</div>")
                    dec = {}
                    for p in props:
                        conf = p.get("confidence", "")
                        ccls = "w-good" if conf == "High" else "w-warn"
                        st.html(f'<div class="plain"><b>{T.esc(p["action"])}</b><br><span class="small">Confidence: '
                                f'<span class="{ccls}">{T.esc(conf)}</span> · Expected effect: {T.esc(p.get("impact", ""))} · '
                                f'Risk: {T.esc(p.get("risk", ""))}</span></div>')
                        if inc["waiting"]:
                            choice = st.radio(p["action_id"], ["Approve", "Reject", "Decide later"], index=2, horizontal=True,
                                              key=f"d_{inc['tid']}_{p['action_id']}", label_visibility="collapsed")
                            note = st.text_input("note (why)", key=f"n_{inc['tid']}_{p['action_id']}", label_visibility="collapsed",
                                                 placeholder="Why? (optional, remembered for similar alerts)")
                            if choice != "Decide later":
                                dec[p["action_id"]] = {"decision": choice.lower(), "note": note}
                    if inc["waiting"] and props:
                        if st.button("Send my decisions", type="primary"):
                            inc["state"] = resume_incident(inc["tid"], dec)
                            inc["waiting"] = False
                            st.rerun()
                    elif decided:
                        st.success(s["steps"][-1]["summary"])
            if TECH or st.toggle("Show the agents' working: every step, the tests and the evidence"):
                st.subheader("1 · What each agent did")
                for k, stp in enumerate(s["steps"], 1):
                    with st.expander(f"{k}. {stp['kind']} · **{stp['name']}** ({stp['by']}, {stp['seconds']} s): {stp['summary'][:160]}"):
                        st.write(stp["summary"])
                        st.json(stp["detail"], expanded=False)
                st.subheader("2 · Correlation: event chain")
                st.caption("Solid arrow = the Critic accepted 'A precedes and predicts B' (Granger p < 0.01 and lift ≥ 1.5 in the "
                           "history before the incident). Dashed = tested and rejected. A link is not proof of cause.")
                dot = ["digraph C { rankdir=LR; bgcolor=\"transparent\"; edge [color=\"#18212b\", fontcolor=\"#4f5d63\", fontsize=9]; node [shape=box, style=\"rounded,filled\", color=\"#c3cfd1\", fontcolor=\"#18212b\", fontname=Helvetica, fontsize=10];"]
                used = {x for l in s.get("chain", []) + s.get("rejected_links", []) for x in (l["cause"], l["effect"])}
                for e in tl["events"]:
                    if e["event_id"] in used or len(used) == 0:
                        col = "#f7e3e5" if e["errors"] or e["new_type"] else "#faf9f6"
                        dot.append(f'"{e["event_id"]}" [label="{e["event_id"]} {e["name"][:28]}\\nfirst {str(e["first_seen"])[11:19]} · {e["during"]}× during", fillcolor="{col}"];')
                for l in s.get("chain", []):
                    dot.append(f'"{l["cause"]}" -> "{l["effect"]}" [label="lag {l["lag_min"]} min\\nlift {l["lift"]}×", penwidth=2];')
                for l in s.get("rejected_links", []):
                    if l["cause"] in used and l["effect"] in used:
                        dot.append(f'"{l["cause"]}" -> "{l["effect"]}" [style=dashed, color="#92a2a6", fontcolor="#5d6a6f", label="rejected"];')
                dot.append("}")
                st.graphviz_chart("\n".join(dot), use_container_width=True)
                st.subheader("3 · Prediction")
                rk = s.get("risk", {})
                st.markdown(f"Risk band now: {T.BAND_MD.get(rk.get('band'), rk.get('band', 'n/a'))} · "
                            f":gray[{rk.get('kind', rk.get('reason', ''))}]")
                if rk.get("test_precision_high") is not None:
                    p2, p3 = st.columns(2)
                    p2.metric(f"High-band precision on test (next {rk['horizon_min']} min)", rk["test_precision_high"],
                              f"base rate {rk['test_base_rate']}", delta_color="off")
                    p3.metric("Minutes since last alert", rk.get("minutes_since_alert"))
                st.write(f"**Escalate to the Advisor:** {s.get('escalate')}")
                if s.get("watch"):
                    st.dataframe(pd.DataFrame(s["watch"])[["event_id", "name", "within_min", "why", "source"]], hide_index=True,
                                 use_container_width=True)
                if inc.get("reveal"):
                    st.dataframe(pd.DataFrame(inc["reveal"]), hide_index=True, use_container_width=True)
                if advised and s.get("proposals"):
                    st.subheader("4 · Advisor: proposed actions")
                    st.dataframe(pd.DataFrame(s["proposals"])[["action_id", "action", "confidence", "impact", "risk", "runbook",
                                                               "matched_signals", "evidence_ids"]], hide_index=True, use_container_width=True)
                dpath = config.RUNS_DIR / "decisions.jsonl"
                if dpath.exists():
                    st.subheader("Decision log (append-only; the Advisor recalls it for similar incidents)")
                    st.dataframe(pd.read_json(dpath, lines=True), hide_index=True, use_container_width=True)
    with tab_eval:
        pj = _json(config.artifacts_dir("bgl") / "predictor.json")
        evals = [_json(p) for p in sorted(config.ARTIFACTS_DIR.glob("incident_eval_*.json"))]
        if pj:
            h = pj["horizons"][str(pj["default_horizon_min"])]
            lt = h["lead_time_test"]
            T.figs([(f"{lt['warned_before']} of {lt['onsets']}", "real BGL incidents warned about in advance", "good"),
                    (f"{lt['lead_minutes_median']:.0f} min", "typical warning time before the incident", ""),
                    (f"{h['test']['precision_high']:.0%}", f"of “High risk” warnings followed by an incident within {pj['default_horizon_min']} min", ""),
                    (f"{h['test']['base_rate']:.0%}", "chance of an incident at a random moment", "")])
            st.caption("Measured on the last 20% of the BGL log, which the model never saw while training.")
        if evals:
            st.markdown("#### Did the agents' forecasts come true?")
            rows = []
            for ev in evals:
                for d, r in ev["datasets"].items():
                    m = r.get("llm") or r.get("rules")
                    if m and m.get("watch_hit_rate") is not None:
                        rows.append({"System": T.NAME.get(d, (d,))[0], "AI model": ev["model"].split(":")[-1],
                                     "Watched messages that appeared": f"{m['watch_hit_rate']:.0%}",
                                     "By chance": f"{m['watch_base_rate']:.0%}"})
            if rows:
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
                st.caption(f"{evals[0]['n_per_dataset']} serious alerts per system from the part of each log kept back for testing.")
        chats = [_json(p) for p in sorted(config.ARTIFACTS_DIR.glob("chat_eval_*.json"))]
        if chats:
            st.markdown("#### Does the assistant pick the right check for a question?")
            rows = []
            for ce in chats:
                for path, r in ce["paths"].items():
                    sm = r["summary"]
                    rows.append({"Who chooses": "fixed rules" if path == "rules" else f"AI agent ({ce['model'].split(':')[-1]})",
                                 "Questions naming the system": f"{sm['named']['routed']} of {sm['named']['of']}",
                                 "Questions in plain business words": f"{sm['plain']['routed']} of {sm['plain']['of']}",
                                 "Made-up ids that got through": sm["fake_ids_used"],
                                 "Typical answer time": f"{sm['median_seconds']:.0f} s"})
            st.dataframe(pd.DataFrame(rows).drop_duplicates(), hide_index=True, use_container_width=True)
            st.caption(f"{chats[0]['questions']} fixed questions (logpulse/eval/chat_eval.py): half name the system "
                       "the way an engineer would, half ask the way a manager would.")
        if TECH:
            st.markdown("#### Technical detail")
            for ev in evals:
                st.markdown(f"**Incident graph on {ev['n_per_dataset']} High test-period incidents per system** "
                            f"(model `{ev['model']}`), rules path vs LLM agents. Watch-list hit rate = share of watched "
                            "events that really appeared in the window after the incident; base rate = how often they "
                            "appear in any window that long.")
                rows = [{"system": d, "path": mode, **r[mode]} for d, r in ev["datasets"].items() for mode in ("rules", "llm") if mode in r]
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
            if pj:
                h = pj["horizons"][str(pj["default_horizon_min"])]
                m1, m2 = st.columns(2)
                m1.metric(f"PR-AUC, next {pj['default_horizon_min']} min", h["test"]["pr_auc"], f"base rate {h['test']['base_rate']}", delta_color="off")
                m2.metric("High band precision / recall", f"{h['test']['precision_high']} / {h['test']['recall_high']}")
                st.caption(f"Model chosen on validation: {h['chosen']} (val PR-AUC {h['val_pr_auc']}). "
                           "Honest limits: we also tested per-midplane prediction, single precursor event types and HDFS early "
                           "warning; none beat simple baselines on the test period (scripts in logpulse/eval/predict_framings).")

# ---------------- 8. Ask LogPulse (team chat: supervisor + 4 specialists) ----------------
elif page.startswith("8"):
    st.title("Ask LogPulse")
    from logpulse.agents import team
    use_llm = LLM != "none (rules path)"
    if TECH and st.checkbox("Use the single chat agent (before v4)", value=False, key="classic_chat"):
        st.caption("Ask in plain English. An AI agent picks which checks to run and answers only from what they return.")
        from logpulse.agents.chat import ask
        if TECH:
            st.caption(f"The Orchestrator agent ({LLM_R}) chooses which tools to call (up to 3) for your question, and can hand an anomaly to the incident team; the Critic "
                       "refuses calls with unseen anomaly ids; every number in the answer must come from the tool results, "
                       "otherwise the answer is rebuilt from them.")
        ex = st.columns(3)
        for k, q in enumerate(["Which system is most at risk right now?", "Someone keeps guessing passwords on our servers. How do we stop it?",
                               "Investigate A-bd751967d5c3e51c"]):
            if ex[k].button(q, key=f"ex{k}"):
                st.session_state["chat_q"] = q
        q = st.chat_input("Ask about the six systems") or st.session_state.pop("chat_q", None)
        hist = st.session_state.setdefault("chat", [])
        if q:
            with st.spinner("Agent choosing tools..."):
                hist.append(ask(q, use_llm=LLM != "none (rules path)"))
        for r in reversed(hist[-5:]):
            with st.chat_message("user"):
                st.write(r["question"])
            with st.chat_message("assistant"):
                st.write(r["answer"])
                if TECH:
                    st.caption(f"Evidence: {', '.join(r['evidence_ids']) or '-'} · tools chosen by {r['tools_chosen_by']} "
                               f"({r.get('tools_via', 'in-process')}) · answer by {r['answer_by']} (gate: {r['gate']}) · {r['seconds']} s")
                else:
                    st.caption(f"Answered from {len(r['calls'])} check(s) on the logs in {r['seconds']:.0f} s. "
                               + ("Every number was checked against them." if r["gate"] == "passed" else "Written from the check results."))
                with st.expander("Which checks it ran and what they returned"):
                    for c, o in zip(r["calls"], r["observations"]):
                        st.markdown(f"**{c['tool']}**({c['dataset']}, {c['arg']!r}) chosen by {c['by']}")
                        st.json(o["result"], expanded=False)
                    if r.get("critic_refused"):
                        st.warning("Critic refused: " + "; ".join(r["critic_refused"]))
                    st.markdown(f"**From the tools (rules summary):** {r['facts_summary']}")
    else:
        alert = st.session_state.pop("team_alert", None)
        if alert or "chat_id" not in st.session_state:
            st.session_state["chat_id"] = team.new_chat_id()
        cid = st.session_state["chat_id"]
        st.caption("A supervisor sends your question to up to four specialists: what happened, what is connected, what is "
                   "next and what to do. They read the logs of all 6 systems, and the answer uses only what they found. "
                   "It remembers this chat, so you can ask follow-ups. Nothing is done until a person approves it.")
        f = team.focus_of(cid)
        top = st.columns([5, 1])
        if f.get("dataset"):
            nm = T.NAME[f["dataset"]]
            top[0].markdown(f"Talking about: **{nm[0]} · {nm[1]}**" + (f", alert `{f['anomaly_id']}`" if TECH and f.get("anomaly_id") else ""))
        else:
            top[0].markdown("Talking about: **all 6 systems**")
        if top[1].button("New chat"):
            st.session_state["chat_id"] = team.new_chat_id()
            st.rerun()
        hist = team.history(cid)
        if not hist and not alert:
            ex = st.columns(3)
            for k, q0 in enumerate(["Which system is most at risk right now?",
                                    "Someone keeps guessing passwords on our servers. How do we stop it?",
                                    "What is going on with the supercomputer, and will it get worse?"]):
                if ex[k].button(q0, key=f"tex{k}"):
                    st.session_state["team_q"] = q0
        decided = st.session_state.setdefault("decided", {})
        for i, m in enumerate(hist):
            with st.chat_message(m["role"]):
                st.write(m["text"])
                if m["role"] != "assistant":
                    continue
                if m.get("evidence_ids"):
                    st.caption("Evidence: " + " · ".join(f"`{e}`" for e in m["evidence_ids"]))
                if TECH:
                    st.caption(f"Specialists chosen by {m['route']}: {', '.join(m['plan']) or '-'} · answer by {m['written_by']} "
                               f"({m['model']}) · gate: {m['gate']} · {m['seconds']} s")
                elif m["plan"]:
                    st.caption(f"{len(m['plan'])} specialist(s) checked the logs in {m['seconds']:.0f} s. "
                               + ("Every number was checked against what they found." if m["gate"] == "passed"
                                  else "Written from what they found."))
                acts = [a for fd in m["findings"] for a in fd["actions"]]
                for a in acts:
                    key = (cid, i, a["action_id"])
                    row = st.columns([6, 1, 1])
                    row[0].markdown(f"**{a['action_id']}** {a['action']}  \n<span class='small'>Impact: {T.esc(a['impact'])} · "
                                    f"risk: {T.esc(a['risk'])} · confidence {a['confidence']}</span>", unsafe_allow_html=True)
                    if key in decided:
                        row[1].markdown(f"**{decided[key].capitalize()}d**")
                    else:
                        for col, d in ((row[1], "approve"), (row[2], "reject")):
                            if col.button(d.capitalize(), key=f"{cid}-{i}-{a['action_id']}-{d}"):
                                team.decide(cid, a, d)
                                decided[key] = d
                                st.toast(f"{a['action_id']} {d}d. Nothing runs: it is logged, and the next advice takes it into account.")
                                st.rerun()
                with st.expander("How the team worked"):
                    for fd in m["findings"]:
                        st.markdown(f"**{fd['title']}** ({fd.get('seconds', 0)} s" + (f"; tools: {', '.join(fd['tools'])}" if TECH else "") + ")")
                        st.markdown("\n".join(f"- {T.esc(x)}" for x in fd["lines"]))
        q = st.chat_input("Ask about any of the 6 systems") or st.session_state.pop("team_q", None)
        trig, foc = "user", None
        if alert:
            q, trig, foc = f"Investigate the alert {alert[2]}", "alert", {"dataset": alert[0], "anomaly_id": alert[1]}
        if q:
            with st.chat_message("user"):
                st.write(q)
            with st.chat_message("assistant"):
                with st.status("The supervisor is reading your question...", expanded=True) as box:
                    for kind, val in team.stream(cid, q, trig, foc, use_llm=use_llm):
                        if kind == "step":
                            box.write(val)
                    box.update(label="Done", state="complete", expanded=False)
            st.rerun()

# ---------------- 7. On-call replay (autonomous) ----------------
elif page.startswith("7"):
    st.title("Autopilot: LogPulse on call")
    st.caption("Plays back the busiest 6 hours of a system's past logs as if they were happening now. LogPulse decides by "
               "itself which alerts to investigate, groups repeats of the same problem, and puts every suggested action in "
               "an inbox for a person to approve.")
    if TECH:
        st.caption("Code triggers: a High anomaly starts an investigation; the same location within 60 min is attached to "
                   "the open incident; a budget caps LLM time.")
    from logpulse.agents.incident import resume_incident
    from logpulse.agents.oncall import busiest_period, replay
    c1, c2, c3, c4 = st.columns([1, 2, 1, 1])
    ds = c1.selectbox("System", [d for d in ["healthapp", "bgl", "openssh", "proxifier", "windows", "hdfs"] if d in datasets],
                      format_func=lambda d: f"{T.NAME[d][0]} · {T.NAME[d][1]}", key="oc_ds")
    start, hours, budget, use_llm = str(busiest_period(ds)), 6, 2, LLM != "none (rules path)"
    if TECH:
        start = c2.text_input("Start (log time)", value=start, help="default: the busiest 6 hours of High anomalies")
        hours = c3.slider("Hours", 1, 12, hours)
        budget = c4.slider("Max investigations", 1, 5, budget)
        use_llm = st.checkbox("LLM agents", value=use_llm, key="oc_llm", help=f"{LLM_R}; off = rules path (seconds)")
    if st.button("Start autopilot", type="primary"):
        feed, end = [], None
        with st.status("On call...", expanded=True) as box:
            for ev in replay(ds, start, hours=hours, max_investigations=budget, use_llm=use_llm):
                feed.append(ev)
                ico = T.KIND_MD.get(ev.get("kind"), ":gray[**loop**]" if ev["who"] == "On-call loop" else ":blue[**detector**]")
                box.write(f"`{ev['ts'][5:16]}` {ico} **{ev['who']}** ({ev['by']}): {ev['text'][:230]}")
                if ev.get("kind") == "end":
                    end = ev
            box.update(label=end["text"] if end else "Done", state="complete", expanded=False)
        st.session_state["oncall"] = {"feed": feed, "end": end, "ds": ds}
    oc = st.session_state.get("oncall")
    if oc and oc.get("end"):
        end = oc["end"]
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Investigated by the agents", end["stats"]["investigated"])
        s2.metric("Repeats grouped into an open incident", end["stats"]["attached"])
        s3.metric("Left for a person (time limit)", end["stats"]["queued"])
        s4.metric("Actions waiting for approval", sum(len(i["proposals"]) for i in end["inbox"]))
        st.subheader("Waiting for your approval")
        if not end["inbox"]:
            T.empty("Nothing waiting: the Advisor abstained or nothing was escalated.")
        for item in end["inbox"]:
            with st.container(key=f"box_inbox_{item['thread_id']}"):
                st.markdown(f"**{item['anomaly_id']}** at {item['at']}: {item['summary']}")
                for w in item.get("withheld", []):
                    st.warning(f"Withheld {w['action_id']}: {w['why_withheld']}")
                dec = {}
                for p in item["proposals"]:
                    a1, a2 = st.columns([1, 3])
                    ch = a1.radio(p["action_id"], ["approve", "reject", "skip"], index=2, horizontal=True, key=f"oc_{item['thread_id']}_{p['action_id']}")
                    a2.markdown(f"{p['action']} · confidence **{p['confidence']}** · impact: {p['impact']} · risk: {p['risk']}")
                    note = a2.text_input("note", key=f"ocn_{item['thread_id']}_{p['action_id']}", label_visibility="collapsed",
                                         placeholder="note (remembered for similar incidents)")
                    if ch != "skip":
                        dec[p["action_id"]] = {"decision": ch, "note": note}
                if item.get("done"):
                    st.success(item["done"])
                elif st.button("Submit decisions", key=f"ocs_{item['thread_id']}"):
                    stt = resume_incident(item["thread_id"], dec)
                    item["done"] = stt["steps"][-1]["summary"]
                    st.rerun()
