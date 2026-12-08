import { useEffect, useRef, useState } from "react";
import { api, askAlert, navigate, streamAsk, useApi } from "../api.js";
import { int } from "../format.js";
import { Badge } from "../ui.jsx";

const ORDER = ["log_lookup", "log_analysis", "correlation", "prediction", "recommendation"];
const JOB = { log_lookup: "What is this log line?", log_analysis: "What happened?", correlation: "What is connected?", prediction: "What is next?", recommendation: "What should we do?" };
const BAND = { "Incident now": "fail", High: "fail", Medium: "warn", Low: "good" };
const SUGGEST = ["Which system is most at risk right now?", "What is happening on the OpenSSH login server?",
  "Why are there so many errors on the BGL supercomputer?", "What will happen next on the Proxifier proxy?"];
const FOLLOW = ["Which anomaly is causing this?", "What is it correlated with?", "What will happen next?", "What should I do first?", "Has this happened before?"];
const TOOL = (t) => t.replaceAll("_", " ");

/* ---------------- one specialist's card ---------------- */
function AgentCard({ f, decisions, onDecide, onAsk }) {
  const [first, ...rest] = f.lines;
  const acts = f.actions || [];
  return (
    <section className="acard">
      <header><div><h3>{f.title}</h3><span className="small muted">{JOB[f.agent]}</span></div><span className="dot ok">Done{f.seconds != null ? ` · ${f.seconds}s` : ""}</span></header>
      {first && <p className="finding">{first}</p>}
      {acts.length > 0 && (
        <div className="found">
          <div className="found-title">Proposed actions (nothing runs until a person approves)</div>
          <ol className="acts">{acts.map((a) => {
            const d = decisions[a.action_id];
            return (
              <li key={a.action_id}>
                <div><b>{a.action_id}</b> {a.action}<div className="small muted">Impact: {a.impact}. Risk: {a.risk}. Confidence {a.confidence}.</div></div>
                {d ? <Badge kind={d === "approve" ? "good" : "neutral"}>{d}d</Badge> : (
                  <span className="row"><button className="chip" onClick={() => onDecide(a, "approve")}>Approve</button><button className="chip" onClick={() => onDecide(a, "reject")}>Reject</button></span>
                )}
              </li>
            );
          })}</ol>
        </div>
      )}
      {rest.filter((l) => !acts.some((a) => l.startsWith(`${a.action_id}:`))).length > 0 && (
        <details><summary className="small">More evidence ({rest.length})</summary>
          <ul className="small" style={{ margin: "6px 0 0", paddingLeft: 18 }}>{rest.filter((l) => !acts.some((a) => l.startsWith(`${a.action_id}:`))).map((l, i) => <li key={i}>{l}</li>)}</ul>
        </details>
      )}
      <footer>
        <span className="small muted">Tools: {f.tools?.length ? f.tools.map(TOOL).join(", ") : "none"}{f.evidence_ids?.length ? ` · evidence ${f.evidence_ids.slice(0, 2).join(", ")}` : ""}</span>
        <button className="chip" onClick={() => onAsk(`About the ${f.title.toLowerCase()} finding: `)}>Ask about this</button>
      </footer>
    </section>
  );
}

/* ---------------- one question and the team's answer ---------------- */
function Turn({ q, m, busy, steps, partial, decisions, onDecide, onAsk }) {
  const found = m ? m.findings : busy ? partial : [];
  const team = ORDER.map((n) => found.find((f) => f.agent === n)).filter(Boolean);
  const auto = q.text.startsWith("Investigate the alert");
  return (
    <article className="turn">
      {auto ? <div className="auto">{q.text} · all four specialists</div>
        : <div className="me"><div>{q.text}</div><span className="small">{q.at}</span></div>}
      {m ? (
        <div className="answer-box">
          <b>LogPulse</b>
          <p>{m.text}</p>
          <span className="small muted">
            {m.written_by === "llm" ? `Worded by ${m.model}, every number checked by code: ${m.gate}` : `Worded by code (${m.gate})`}
            {` · ${m.seconds}s`}{m.route ? ` · supervisor picked by ${m.route === "llm" ? "the AI" : m.route === "alert" ? "alert: all four" : m.route === "log lines" ? "code: pasted log lines" : "keywords"}` : ""}
            {m.evidence_ids?.length ? ` · evidence ${m.evidence_ids.slice(0, 3).join(", ")}` : ""}
          </span>
        </div>
      ) : busy ? (
        <div className="answer-box pending"><b>LogPulse</b>
          <p className="muted">{!steps.length ? "The supervisor is choosing specialists…" : partial.length && steps.length > partial.length + 1 ? "The writer is wording the answer; code checks every number before you see it…" : "The specialists are working…"}</p>
          {steps.length > 0 && <ol className="tl">{steps.map((s, i) => <li key={i}><span className="mono">{i + 1}</span><span>{s}</span></li>)}</ol>}
        </div>
      ) : null}
      {team.length > 0 && <div className="team">{team.map((f) => <AgentCard key={f.agent} f={f} decisions={decisions} onDecide={onDecide} onAsk={onAsk} />)}</div>}
    </article>
  );
}

/* ---------------- side panels ---------------- */
function SystemsPanel({ onAsk }) {
  const [d] = useApi("/systems");
  return (
    <section className="card">
      <div className="spread"><h2>Systems</h2><button className="chip" onClick={() => navigate("/systems")}>All</button></div>
      <p className="small muted">Risk now; serious alerts in the last day of each log vs a usual day</p>
      {!d && <p className="muted">Loading…</p>}
      {d?.systems.map((r) => (
        <button key={r.system} className="level" onClick={() => onAsk(`What is happening on the ${r.name} ${r.sub}?`)} title="Ask about this system">
          <span className="spread"><span><b>{r.name}</b> <span className="small muted">{r.sub}</span></span><Badge kind={BAND[r.risk_band_now] || "neutral"}>{r.band_plain}</Badge></span>
          <span className="bar-track"><span className="bar-fill" style={{ display: "block", width: `${Math.min(100, (r.vs_usual || 0) * 50)}%`, background: (r.vs_usual || 0) > 1.2 ? "var(--clay)" : "var(--olive)" }} /></span>
          <span className="small muted">{int(r.high_anomalies_last_day_of_log)} serious last day · usual {r.high_per_day_usual}/day</span>
        </button>
      ))}
    </section>
  );
}

function AlertsPanel({ system, onError }) {
  const [d] = useApi(system ? `/alerts/${system}` : null);
  if (!system) return null;
  return (
    <section className="card">
      <div className="spread"><h2>Serious alerts</h2><button className="chip" onClick={() => navigate(`/alerts/${system}`)}>All</button></div>
      <p className="small muted">{d ? `${d.name}: ${int(d.total_high)} in the whole log` : "Loading…"}</p>
      {d?.alerts.slice(0, 4).map((a) => (
        <button key={a.anomaly_id} className="level" onClick={() => askAlert(system, d.name, a).catch((e) => onError(e.message))}>
          <span className="spread"><span className="mono small">{a.start.slice(0, 16)}</span><Badge kind="fail">{a.severity}</Badge></span>
          <span>{a.plain}</span>
          <span className="small muted">Ask the team about this alert →</span>
        </button>
      ))}
    </section>
  );
}

/* ---------------- page ---------------- */
export default function Chat({ arg }) {
  const [chats, setChats] = useState([]);
  const [chat, setChat] = useState(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState(null);
  const [useLlm, setUseLlm] = useState(true);
  const box = useRef(null), end = useRef(null);
  const current = arg || null;

  const streaming = useRef(false);
  const loadList = () => api("/chats").then(setChats).catch((e) => setError(e.message));
  useEffect(() => { loadList(); }, [current]);

  // load the chat; if another page handed it a first question, stream that now
  useEffect(() => {
    if (!current) { setChat(null); return; }
    let alive = true, timer;
    const tick = () => api(`/chats/${current}`).then((c) => {
      if (!alive || streaming.current) return;
      setChat(c);
      const pending = sessionStorage.getItem(`pending-${current}`);
      if (pending) { sessionStorage.removeItem(`pending-${current}`); ask(current, JSON.parse(pending), c); return; }
      if (c.busy) timer = setTimeout(tick, 800); else loadList();     // started elsewhere: poll until it is done
    }).catch((e) => alive && setError(e.message));
    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, [current]);

  const msgs = chat?.messages || [];
  useEffect(() => { end.current?.scrollTo({ top: end.current.scrollHeight, behavior: "smooth" }); }, [msgs.length, chat?.steps?.length, chat?.partial?.length]);

  const act = (fn) => { setError(null); return fn().catch((e) => setError(e.message)); };
  const newChat = async () => { const c = await api("/chats", {}); navigate(`/chat/${c.id}`); box.current?.focus(); return c; };

  // stream one question: steps, then each specialist's card as it finishes, then the checked answer
  const ask = (id, body, base) => act(async () => {
    streaming.current = true;
    setChat({ ...(base || {}), id, busy: true, steps: [], partial: [], error: null,
              messages: [...(base?.messages || []), { role: "user", text: body.text, at: new Date().toTimeString().slice(0, 8) }] });
    try {
      await streamAsk(id, { use_llm: useLlm, ...body }, (e) => setChat((c) => {
        if (e.type === "step") return { ...c, steps: [...c.steps, e.data] };
        if (e.type === "finding") return { ...c, partial: [...c.partial, e.data] };
        if (e.type === "done") return { ...c, busy: false, messages: [...c.messages, e.data], focus: e.data.focus };
        if (e.type === "error") return { ...c, busy: false, error: e.data };
        return c;
      }));
    } finally {
      streaming.current = false;
      setChat((c) => ({ ...c, busy: false }));
      loadList();
    }
  });
  const send = (text) => {
    const q = (text ?? draft).trim();
    if (!q || chat?.busy) return;
    setDraft("");
    if (current) return ask(current, { text: q }, chat);
    return act(async () => { const c = await newChat(); sessionStorage.setItem(`pending-${c.id}`, JSON.stringify({ text: q })); });
  };
  const startAsk = (text) => { setDraft(text); box.current?.focus(); };
  const decide = (action, decision) => act(async () => {
    await api(`/chats/${current}/decisions`, { action, decision });
    setChat((c) => ({ ...c, decisions: { ...c.decisions, [action.action_id]: decision } }));
  });

  // pair each question with the answer that follows it
  const turns = [];
  msgs.forEach((m, i) => { if (m.role === "user") turns.push({ q: m, m: msgs[i + 1]?.role === "assistant" ? msgs[i + 1] : null }); });
  const alertChats = chats.filter((c) => c.by === "alert"), mine = chats.filter((c) => c.by !== "alert");
  const focus = chat?.focus?.dataset ? chat.focus : msgs.filter((m) => m.role === "assistant").slice(-1)[0]?.focus;
  const sysName = (d) => ({ bgl: "BGL supercomputer", hdfs: "HDFS storage cluster", openssh: "OpenSSH login server", proxifier: "Proxifier network proxy", healthapp: "HealthApp backend", windows: "Windows servers" })[d];

  return (
    <div className="live">
      <div className="live-head">
        <div>
          <h1>Ask LogPulse</h1>
          <div className="small muted">A supervisor sends your question to four specialists (log analysis, correlation, prediction, recommendation). Code tools find the facts; the AI only words them, and code checks every number.</div>
        </div>
        <div className="row">
          <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} />AI on (off = fallback: keyword routing + code-written answers)</label>
          <button className="btn" onClick={() => act(newChat)}>+ New chat</button>
        </div>
      </div>
      {error && <div className="callout crit">{error}</div>}
      {chat?.error && <div className="callout crit">The team stopped: {chat.error}</div>}

      <div className="live-main">
        <aside className="card chats">
          <div className="label">Alert investigations</div>
          {!alertChats.length && <p className="small muted">None yet. Pick a serious alert on the right or on the alerts page.</p>}
          {alertChats.map((c) => (
            <button key={c.id} className={`chat ${c.id === current ? "on" : ""}`} onClick={() => navigate(`/chat/${c.id}`)}>
              <span className="spread"><Badge kind="fail">Alert</Badge>{c.busy && <span className="small muted">working…</span>}</span>
              <b>{c.title}</b>
            </button>
          ))}
          <div className="label">Your chats</div>
          {!mine.length && <p className="small muted">Ask anything about the 6 systems.</p>}
          {mine.map((c) => <button key={c.id} className={`chat ${c.id === current ? "on" : ""}`} onClick={() => navigate(`/chat/${c.id}`)}><span className="spread"><b>{c.title}</b>{c.busy && <span className="small muted">working…</span>}</span></button>)}
        </aside>

        <section className="card conv">
          <header className="spread">
            <h2>{chat ? chat.title : "New chat"}</h2>
            {focus?.dataset && <span className="small muted">Talking about: <b>{sysName(focus.dataset)}</b>{focus.anomaly_id ? <> · alert <span className="mono">{focus.anomaly_id}</span></> : ""}</span>}
          </header>
          <div className="scroll" ref={end}>
            {!turns.length && (
              <div className="empty">
                <p>Ask about any of the 6 systems, or open a serious alert. Follow-up questions remember what you were talking about.</p>
                <div className="row" style={{ justifyContent: "center", flexWrap: "wrap" }}>{SUGGEST.map((q) => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}</div>
              </div>
            )}
            {turns.map((t, i) => <Turn key={i} q={t.q} m={t.m} busy={chat?.busy && i === turns.length - 1} steps={chat?.steps || []} partial={chat?.partial || []} decisions={chat?.decisions || {}} onDecide={decide} onAsk={startAsk} />)}
            {turns.length > 0 && !chat?.busy && <div className="row" style={{ flexWrap: "wrap", marginTop: 8 }}>{FOLLOW.map((q) => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}</div>}
          </div>
          <form className="ask" onSubmit={(e) => { e.preventDefault(); send(); }}>
            <textarea ref={box} rows={2} aria-label="Ask LogPulse" placeholder={focus?.anomaly_id ? `Ask about alert ${focus.anomaly_id}, or paste log lines` : "Ask about the logs, or paste log lines (Shift+Enter for a new line)"} value={draft} maxLength={4000}
              onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (draft.trim() && !chat?.busy) send(); } }} disabled={chat?.busy} />
            <button className="btn" disabled={!draft.trim() || chat?.busy}>Send</button>
          </form>
        </section>
        <div className="side-panels"><SystemsPanel onAsk={startAsk} /><AlertsPanel system={focus?.dataset || "openssh"} onError={setError} /></div>
      </div>
    </div>
  );
}
