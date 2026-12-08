// Flowcharts for the presentation: what goes in, each step (who does it: code, model, agent, person), what comes out.
// [label, fill, bar colour]: each kind has its own hue; the word on the box says the same, so colour is never the only cue.
const WHO = {
  data: ["data", "#fbf6ea", "#9c8a66"],
  code: ["code", "#dde7ef", "#3b6e8f"],
  model: ["model", "#e3ebd0", "#5f6d1f"],
  agent: ["agent", "#f6d9c2", "#a8481f"],
  person: ["person", "#e9dff0", "#6e4f8c"],
};

function Box({ s }) {
  const [tag, bg, bar] = WHO[s.who] || WHO.code;
  return (
    <div style={{ background: bg, border: `1px solid ${bar}`, borderTop: `5px solid ${bar}`, borderRadius: 6, padding: "6px 8px", minWidth: 0, flex: "1 1 0" }}>
      <div className="small" style={{ fontFamily: "var(--mono)", fontSize: 10, textTransform: "uppercase", fontWeight: 700, color: "var(--ink)" }}>{tag}</div>
      <b style={{ fontSize: 13 }}>{s.title}</b>
      {s.text && <div className="small" style={{ marginTop: 2 }}>{s.text}</div>}
    </div>
  );
}
const Arrow = () => <div aria-hidden style={{ alignSelf: "center", color: "var(--ink-2)", fontSize: 18, padding: "0 2px" }}>→</div>;

/** steps: a list; an item that is a list is drawn as parallel boxes stacked in one column. */
export function Flow({ steps, legend = true }) {
  const used = [...new Set(steps.flat().map((x) => x.who || "code"))];
  return (
    <div>
    <div style={{ display: "flex", alignItems: "stretch", gap: 4, overflowX: "auto", paddingBottom: 4 }}>
      {steps.map((s, i) => (
        <div key={i} style={{ display: "contents" }}>
          {i > 0 && <Arrow />}
          {Array.isArray(s)
            ? <div style={{ display: "flex", flexDirection: "column", gap: 4, flex: "1.2 1 0", borderLeft: "2px solid var(--rule)", borderRight: "2px solid var(--rule)", padding: "0 4px" }}>{s.map((x) => <Box key={x.title} s={x} />)}</div>
            : <Box s={s} />}
        </div>
      ))}
    </div>
    {legend && <div style={{ marginTop: 6 }}><Key only={used} /></div>}
    </div>
  );
}

const MEANS = { data: "input or output", code: "plain code, same answer every time", model: "trained ML model or detectors",
  agent: "an agent: own role and tools (LLM or rules)", person: "a human" };
export const Key = ({ only }) => (
  <div className="row small" style={{ gap: 12, flexWrap: "wrap" }}>
    {Object.entries(WHO).filter(([k]) => !only || only.includes(k)).map(([k, [tag, bg, bar]]) => (
      <span key={k} className="row" style={{ gap: 4 }}>
        <span style={{ width: 16, height: 12, background: bg, border: `1px solid ${bar}`, borderTop: `4px solid ${bar}`, display: "inline-block" }} />
        <b>{tag}</b> <span className="muted">{MEANS[k]}</span></span>))}
  </div>
);

export const FLOWS = {
  m3: [
    { who: "data", title: "Log lines" },
    { who: "code", title: "Parser", text: "which system, which event type" },
    { who: "agent", title: "Log analysis", text: "normal or anomaly?" },
    { who: "agent", title: "Correlation", text: "what comes before what" },
    { who: "agent", title: "Prediction", text: "how risky now" },
    { who: "agent", title: "Forecasting", text: "what comes next" },
    { who: "agent", title: "Recommendation", text: "what to do" },
    { who: "person", title: "You", text: "approve or reject" },
  ],
  pipeline: [
    { who: "data", title: "Raw logs", text: "6 systems" },
    { who: "code", title: "Parse", text: "line → event type" },
    { who: "code", title: "Group", text: "time windows or sessions" },
    { who: "model", title: "Detect", text: "detectors vote" },
    { who: "code", title: "Serious alert", text: "with raw-line evidence" },
  ],
  team: [
    { who: "data", title: "Question or alert" },
    { who: "agent", title: "Supervisor", text: "picks who answers" },
    [
      { who: "agent", title: "Log analysis" },
      { who: "agent", title: "Correlation" },
      { who: "agent", title: "Prediction" },
      { who: "agent", title: "Recommendation" },
    ],
    { who: "agent", title: "Writer", text: "LLM, 3 sentences" },
    { who: "code", title: "Code gate", text: "checks every number" },
    { who: "person", title: "You", text: "approve or reject" },
  ],
  correlation: [
    { who: "data", title: "Alert", text: "its time and place" },
    { who: "code", title: "Event types", text: "what is unusual in it" },
    { who: "agent", title: "Pick pairs", text: "A → B to test" },
    { who: "code", title: "Test", text: "A first? lag test p < 0.01, lift ≥ 1.5" },
    { who: "data", title: "Link", text: "A precedes and predicts B" },
  ],
  prediction: [
    { who: "data", title: "Log history", text: "cut into time slots" },
    { who: "code", title: "Features", text: "counts, recent alerts" },
    { who: "model", title: "Risk model", text: "chosen on validation" },
    { who: "code", title: "Band", text: "Low / Medium / High" },
    { who: "agent", title: "Prediction agent", text: "reports band + how it was tested" },
  ],
  forecasting: [
    { who: "data", title: "Link A → B" },
    { who: "code", title: "A seen now?" },
    { who: "agent", title: "Forecast", text: "B within N min" },
    { who: "code", title: "Check later", text: "did B happen?" },
    { who: "code", title: "vs chance", text: "how often B happens anyway" },
  ],
};

/** One small flowchart per agent for "How the agents work". `how` = the method in plain words (shown under the flow). */
export const AGENTS = [
  { name: "Orchestrator", llm: "llama3.2", what: "Plans the run: which systems, in what order, sessions or time windows.",
    steps: [
      { who: "data", title: "6 systems" },
      { who: "agent", title: "Propose plan", text: "order, sessions or windows" },
      { who: "code", title: "Validate", text: "same systems, allowed grouping; up to 2 replans" },
      { who: "data", title: "Plan" },
    ], fallback: "No LLM or no valid plan: the default plan (small systems first)." },
  { name: "Parser agent", llm: "llama3.2", what: "Finds where time, level and message sit in each line of a new log format.",
    steps: [
      { who: "data", title: "200 sample lines" },
      { who: "agent", title: "Propose layout", text: "time, level, message" },
      { who: "code", title: "Test", text: "on the whole first chunk; up to 3 tries" },
      { who: "code", title: "Drain3", text: "line → event type, frozen after training" },
      { who: "data", title: "layout.json", text: "saved; reruns skip the LLM" },
    ], fallback: "No LLM: the built-in layout, tested the same way." },
  { name: "Log analysis", llm: "llama3.2", what: "Picks the detectors, runs them, collects alerts with their raw-line evidence.",
    steps: [
      { who: "data", title: "Event counts", text: "per window or session" },
      { who: "agent", title: "Pick detectors", text: "the 3 core ones always run" },
      { who: "model", title: "Detectors vote", text: "2 or more agree → High" },
      { who: "code", title: "Alerts + evidence", text: "raw lines, top event types" },
      { who: "agent", title: "Draft summary" },
    ], fallback: "No LLM: all default detectors and a rules summary." },
  { name: "Critic + code gate", llm: "no LLM", what: "Checks the draft before anyone sees it.",
    steps: [
      { who: "data", title: "Draft" },
      { who: "code", title: "Critic", text: "evidence present? noisy detector? sends back once" },
      { who: "code", title: "Code gate", text: "every number must be in the facts" },
      { who: "data", title: "Findings" },
    ] },
  { name: "Correlation", llm: "qwen2.5:7b", what: "Finds which event types come before the alert and reliably predict others.",
    steps: [
      { who: "data", title: "Alert" },
      { who: "code", title: "Timeline", text: "the hour before and during; nothing after" },
      { who: "agent", title: "Pick pairs", text: "A → B worth testing" },
      { who: "code", title: "Lagged test", text: "p < 0.01 and lift ≥ 1.5" },
      { who: "code", title: "Critic", text: "both in this alert, A first; else retry once" },
      { who: "data", title: "Link", text: "A precedes and predicts B" },
    ],
    how: ["Count each event type per minute over the 7 days before the alert.",
      "Granger test: do A's last 1–10 minutes of counts improve the forecast of B beyond B's own past? Keep if p < 0.01.",
      "Lift: how often B follows within minutes after A, divided by how often B follows any minute. Keep if 1.5 or more.",
      "We say \"A precedes and predicts B\", never \"causes\"."] },
  { name: "Prediction", llm: "qwen2.5:7b", what: "Says how risky the system is right now and what to watch for next.",
    steps: [
      { who: "data", title: "Now", text: "the last 10-minute slot" },
      { who: "model", title: "Risk model", text: "chance of an alert in the next 60 min" },
      { who: "code", title: "Band", text: "Low / Medium / High" },
      { who: "agent", title: "Watch list", text: "from accepted links; escalate?" },
      { who: "code", title: "Critic", text: "watch items from links; escalation matches the band" },
    ],
    how: ["BGL (labelled): history cut into 10-minute slots; target = does an alert start within 60 min?",
      "Two models trained on the first 60% of time: a recency table (chance of an alert given time since the last one) and LightGBM (event counts). The validation period picked the recency table.",
      "Bands: High and Medium thresholds were set on validation, then frozen; results reported on the test period.",
      "Other systems have no labels: risk = how high the detector scores are now vs their history, marked \"unsupervised\". HDFS blocks fail within seconds, so it has no lead time."] },
  { name: "Forecasting", llm: "no LLM", what: "Checks each forecast against what the log really did next.",
    steps: [
      { who: "data", title: "Link A → B" },
      { who: "code", title: "A seen now?" },
      { who: "code", title: "Forecast", text: "B within N min" },
      { who: "code", title: "Check later", text: "did B happen?" },
      { who: "code", title: "vs chance", text: "how often B happens anyway" },
    ] },
  { name: "Recommendation", llm: "qwen2.5:7b", what: "Suggests actions from our runbooks; a person approves.",
    steps: [
      { who: "data", title: "High or escalated alert" },
      { who: "agent", title: "Write searches" },
      { who: "code", title: "Runbook search", text: "BM25; stays silent when weak" },
      { who: "agent", title: "Pick actions" },
      { who: "code", title: "Add confidence + evidence", text: "hides actions rejected before" },
      { who: "person", title: "Approve / reject", text: "nothing executes" },
    ] },
];

/** The team chat as a graph (agents/team.py): parallel specialists, the review loop, and the fallbacks (dashed). */
export function TeamGraph() {
  const W = 130, H = 56;
  const N = {
    q: { x: 10, y: 120, who: "data", title: "Question or alert" },
    mem: { x: 170, y: 14, who: "data", title: "Chat memory", text: "which system, which alert" },
    sup: { x: 170, y: 120, who: "agent", title: "Supervisor", text: "LLM picks specialists" },
    kw: { x: 170, y: 236, who: "code", title: "Keyword rules", text: "picks them without an LLM" },
    s1: { x: 345, y: 16, who: "agent", tag: "agent · rules", title: "Log analysis", text: "what happened" },
    s2: { x: 345, y: 84, who: "agent", tag: "agent · rules", title: "Correlation", text: "what is connected" },
    s3: { x: 345, y: 152, who: "agent", tag: "agent · rules", title: "Prediction", text: "what is next" },
    s4: { x: 345, y: 220, who: "agent", tag: "agent · rules", title: "Recommendation", text: "what to do" },
    rev: { x: 540, y: 120, who: "code", title: "Review", text: "is every part answered?" },
    wr: { x: 710, y: 120, who: "agent", title: "Writer", text: "LLM, max 3 sentences" },
    gate: { x: 880, y: 120, who: "code", title: "Code gate", text: "numbers, labels, no \"caused\"" },
    safe: { x: 795, y: 236, who: "code", title: "Code-written answer", text: "built from the findings" },
    you: { x: 1050, y: 120, who: "person", title: "You", text: "approve or reject actions" },
  };
  const L = (n) => [N[n].x, N[n].y + H / 2], R = (n) => [N[n].x + W, N[n].y + H / 2];
  const T = (n) => [N[n].x + W / 2, N[n].y], B = (n) => [N[n].x + W / 2, N[n].y + H];
  const line = (a, b) => `M${a[0]},${a[1]} C${(a[0] + b[0]) / 2},${a[1]} ${(a[0] + b[0]) / 2},${b[1]} ${b[0]},${b[1]}`;
  const vline = (a, b) => `M${a[0]},${a[1]} C${a[0]},${(a[1] + b[1]) / 2} ${b[0]},${(a[1] + b[1]) / 2} ${b[0]},${b[1]}`;
  const E = [
    [line(R("q"), L("sup"))], [vline(B("mem"), T("sup")), "dash", "remembers", 240, 104],
    [vline(B("sup"), T("kw")), "dash", "no LLM", 240, 216],
    ...["s1", "s2", "s3", "s4"].map((s) => [line(R("sup"), L(s))]),
    [line(R("kw"), L("s4")), "dash"],
    ...["s1", "s2", "s3", "s4"].map((s) => [line(R(s), L("rev"))]),
    [`M${T("rev")[0]},${T("rev")[1]} C${T("rev")[0]},6 ${R("s1")[0] + 60},6 ${R("s1")[0] + 4},${N.s1.y + 12}`, "dash", "a part not answered → 1 more specialist (once)", 612, 12],
    [line(R("rev"), L("wr"))], [line(R("wr"), L("gate"))], [line(R("gate"), L("you")), null, "passes", 1030, 140],
    [vline(B("wr"), [N.safe.x + 30, N.safe.y]), "dash", "no LLM", 752, 216],
    [vline(B("gate"), [N.safe.x + W - 10, N.safe.y]), "dash", "check fails", 946, 216],
    [line([N.safe.x + W + 40, N.safe.y + H / 2], B("you")), "dash"],
  ];
  return (
    <div>
      <svg viewBox="0 0 1190 300" style={{ width: "100%", height: "auto", display: "block" }} role="img"
        aria-label="Question goes to the supervisor, which sends it to up to four specialists in parallel; a review can add one more; the writer drafts; the code gate checks; fallbacks use keyword rules and a code-written answer.">
        <defs><marker id="tg-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#6f5f48" /></marker></defs>
        <rect x="330" y="6" width="160" height="282" rx="8" fill="none" stroke="#cdbd9a" strokeDasharray="2 3" />
        <text x="410" y="298" textAnchor="middle" fontSize="11" fill="#6f5f48">run in parallel</text>
        {E.map(([d, kind, label, lx, ly], i) => (
          <g key={i}>
            <path d={d} fill="none" stroke="#6f5f48" strokeWidth="1.6" strokeDasharray={kind === "dash" ? "5 4" : null} markerEnd="url(#tg-arrow)" />
            {label && <text x={lx} y={ly} textAnchor="middle" fontSize="11" fill="#2a1f14" style={{ paintOrder: "stroke", stroke: "#fbf6ea", strokeWidth: 4 }}>{label}</text>}
          </g>
        ))}
        {Object.entries(N).map(([k, n]) => {
          const [tag, bg, bar] = WHO[n.who];
          return (
            <g key={k}>
              <rect x={n.x} y={n.y} width={W} height={H} rx="6" fill={bg} stroke={bar} />
              <rect x={n.x} y={n.y} width={W} height="5" rx="2" fill={bar} />
              <text x={n.x + 8} y={n.y + 17} fontSize="9" fontWeight="700" fontFamily="var(--mono)" fill="#2a1f14">{(n.tag || tag).toUpperCase()}</text>
              <text x={n.x + 8} y={n.y + 32} fontSize="12.5" fontWeight="700" fill="#2a1f14">{n.title}</text>
              {n.text && <text x={n.x + 8} y={n.y + 47} fontSize="10.5" fill="#2a1f14">{n.text}</text>}
            </g>
          );
        })}
      </svg>
      <div className="row small" style={{ gap: 12, flexWrap: "wrap", marginTop: 6 }}>
        <Key only={["data", "code", "agent", "person"]} />
        <span className="row" style={{ gap: 4 }}><svg width="28" height="8"><path d="M0,4 H28" stroke="#6f5f48" strokeWidth="1.6" /></svg>normal path</span>
        <span className="row" style={{ gap: 4 }}><svg width="28" height="8"><path d="M0,4 H28" stroke="#6f5f48" strokeWidth="1.6" strokeDasharray="5 4" /></svg>fallback or loop</span>
      </div>
    </div>
  );
}
