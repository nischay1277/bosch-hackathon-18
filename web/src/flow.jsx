// Flowcharts for the presentation: what goes in, each step (who does it: code, model, agent, person), what comes out.
const WHO = { code: ["code", "var(--sand)"], model: ["model", "#efe2bf"], agent: ["agent", "#f1d8c4"], person: ["person", "#e6e6c4"], data: ["data", "var(--card)"] };

function Box({ s }) {
  const [tag, bg] = WHO[s.who] || WHO.code;
  return (
    <div style={{ background: bg, border: "1px solid var(--rule)", borderRadius: 6, padding: "8px 10px", minWidth: 120, flex: "1 1 0" }}>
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
  pipeline: [
    { who: "data", title: "Raw logs", text: "6 systems, read from the archives as a stream" },
    { who: "code", title: "Parse", text: "adapter splits the header; Drain3 turns each line into an event type" },
    { who: "code", title: "Group", text: "5-min windows, node windows (BGL) or block sessions (HDFS); counts per event type" },
    { who: "model", title: "Detect", text: "new types, unusual mix, error spikes, isolation forest, LightGBM where labelled" },
    { who: "code", title: "Serious alert + evidence", text: "2+ detectors agree or an error spike; raw line numbers, SHAP" },
  ],
  team: [
    { who: "data", title: "Alert or question" },
    { who: "agent", title: "Supervisor", text: "picks the specialists the question needs; an alert gets all four" },
    [
      { who: "agent", title: "Log analysis", text: "what happened" },
      { who: "agent", title: "Correlation", text: "what is connected" },
      { who: "agent", title: "Prediction", text: "what is next" },
      { who: "agent", title: "Recommendation", text: "what to do (runbooks)" },
    ],
    { who: "code", title: "Review", text: "any part of the question not covered? one more specialist, once" },
    { who: "model", title: "Writer", text: "local Ollama words the findings in 3 sentences" },
    { who: "code", title: "Code gate", text: "every number and its label must be in the findings; no 'caused'" },
    { who: "person", title: "You", text: "approve or reject each action; nothing runs; the decision is remembered" },
  ],
  correlation: [
    { who: "data", title: "The alert", text: "its time window and place (node group, block or whole system)" },
    { who: "code", title: "Event timeline", text: "event types in the alert vs usual, in order of first appearance" },
    { who: "agent", title: "Pick pairs A → B", text: "the Correlation agent chooses which pairs to test (rules if the AI is off)" },
    { who: "code", title: "Critic: order", text: "A must be seen before B, or the pair is rejected" },
    { who: "code", title: "Lagged test", text: "Granger test on 1-min counts, p < 0.01, and B follows A ≥ 1.5× more often than chance" },
    { who: "data", title: "Event chain", text: "'A precedes and predicts B, L min later'; rejected pairs keep their reason" },
  ],
  prediction: [
    { who: "data", title: "Whole log", text: "BGL: 10-min slots. Others: the same windows the detectors use" },
    { who: "code", title: "Features", text: "BGL: counts of the top 200 event types, the hour before, minutes since the last alert, alerts in the last 6 h, volume" },
    { who: "model", title: "Risk model", text: "BGL (labelled): LightGBM vs a recency table, the better one chosen on validation. Others: detector scores as a percentile of training, smoothed (unsupervised)" },
    { who: "code", title: "Band", text: "Low / Medium / High from thresholds frozen on validation (others: its 80% and 95% quantiles)" },
    { who: "code", title: "Tested", text: "precision and recall at High on the test months the model never saw (BGL)" },
    { who: "agent", title: "Prediction agent", text: "reads the band and how it was tested; never makes up a number" },
  ],
  forecasting: [
    { who: "data", title: "Kept links A → B", text: "from the Correlation agent" },
    { who: "code", title: "A seen in this alert?", text: "only links whose A appears here are used" },
    { who: "agent", title: "Forecast", text: "'watch for B within L + 10 min' (at most 60)" },
    { who: "code", title: "Check afterwards", text: "did B appear in that window after the alert? The agents never see this part of the log" },
    { who: "code", title: "Compare with chance", text: "how often B appears in any window that long in the 72 h before" },
  ],
};
