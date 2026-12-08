// Flowcharts for the presentation: what goes in, each step (who does it: code, model, agent, person), what comes out.
const WHO = { code: ["code", "var(--sand)"], model: ["model", "#efe2bf"], agent: ["agent", "#f1d8c4"], person: ["person", "#e6e6c4"], data: ["data", "var(--card)"] };

function Box({ s }) {
  const [tag, bg] = WHO[s.who] || WHO.code;
  return (
    <div style={{ background: bg, border: "1px solid var(--rule)", borderRadius: 6, padding: "6px 8px", minWidth: 0, flex: "1 1 0" }}>
      <div className="small muted" style={{ fontFamily: "var(--mono)", fontSize: 10, textTransform: "uppercase" }}>{tag}</div>
      <b style={{ fontSize: 13 }}>{s.title}</b>
      {s.text && <div className="small" style={{ marginTop: 2 }}>{s.text}</div>}
    </div>
  );
}
const Arrow = () => <div aria-hidden style={{ alignSelf: "center", color: "var(--ink-2)", fontSize: 18, padding: "0 2px" }}>→</div>;

/** steps: a list; an item that is a list is drawn as parallel boxes stacked in one column. */
export function Flow({ steps }) {
  return (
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
  );
}

export const Key = () => (
  <div className="row small" style={{ gap: 10, flexWrap: "wrap" }}>
    {Object.entries(WHO).map(([k, [tag, bg]]) => <span key={k} className="row" style={{ gap: 4 }}><span style={{ width: 14, height: 10, background: bg, border: "1px solid var(--rule)", display: "inline-block" }} />{tag}</span>)}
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
    { who: "model", title: "Writer", text: "3 sentences" },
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
