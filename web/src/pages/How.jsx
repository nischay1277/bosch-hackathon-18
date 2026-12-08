import { navigate, useApi } from "../api.js";
import { Badge, Card, Loading, PageHead } from "../ui.jsx";
import { FLOWS, Flow, Key } from "../flow.jsx";
import { AfterPlot, PairPlot, RiskPlot } from "../plots.jsx";
import { ModelCard, Section } from "./Milestone3.jsx";

/** One worked example: a real alert from docs/demo_examples.json, loaded through the same API as the Milestone 3 page. */
function Example({ ex, children }) {
  const [d, err] = useApi(ex ? `/m3/${ex.system}/${ex.anomaly_id}` : null);
  if (!ex) return <p className="muted">No example for this system yet.</p>;
  return (
    <Card title={`Example: ${ex.name} ${ex.sub}, alert ${ex.anomaly_id}`} sub={`${ex.start} · ${ex.plain} · ${ex.scope}`}
      right={<button className="chip" onClick={() => navigate(`/m3/lines/${ex.system}/${ex.anomaly_id}`)}>Open in Milestone 3</button>}>
      {!d ? <Loading err={err} /> : children(d)}
    </Card>
  );
}

export default function How() {
  const [e] = useApi("/examples");
  const ex = e?.examples || {};
  // forecasting example: the forecast that came true for the rarest event (lowest base rate)
  const fc = Object.values(ex).filter((x) => x.forecast?.base_rate != null).sort((a, b) => a.forecast.base_rate - b.forecast.base_rate)[0];
  return (
    <div className="stack">
      <PageHead title="How the agents work">Agents decide, tools compute, code gates. The AI never produces a number. Each part below has its flowchart and one real example from our logs.</PageHead>

      <Section id="architecture" n="1" title="Architecture: from raw logs to an answer you approve">
        <Card title="a. Raw logs to serious alerts (runs once per system, code + models)"><Flow steps={FLOWS.pipeline} /></Card>
        <Card title="b. The agent team (runs per alert or question, LangGraph)"><Flow steps={FLOWS.team} /><div className="mt"><Key /></div>
          <p className="small muted" style={{ marginBottom: 0 }}>The four specialists run in parallel. Each chat is a thread in SQLite, so follow-up questions remember the alert. Same code behind both screens: <span className="mono">logpulse/agents/team.py</span>.</p>
        </Card>
      </Section>

      <Section id="correlation" n="2" title="Correlation: how it links events">
        <Card title="Flowchart"><Flow steps={FLOWS.correlation} /></Card>
        {!e ? <Loading /> : <Example ex={ex.bgl || ex.openssh}>{(d) => (<>
          <p><b>{(ex.bgl || ex.openssh).link}.</b> {d.correlation.links.length} links kept, {d.correlation.rejected} rejected.</p>
          {d.plots.pair && <PairPlot pair={d.plots.pair} />}
        </>)}</Example>}
      </Section>

      <Section id="prediction" n="3" title="Prediction: how it scores risk">
        <Card title="Flowchart"><Flow steps={FLOWS.prediction} /></Card>
        {!e ? <Loading /> : <Example ex={ex.bgl}>{(d) => (<>
          <ModelCard how={d.prediction.how} />
          {d.prediction.at_alert?.available && <p className="small">At this alert the band was <Badge kind={d.prediction.at_alert.band === "Low" ? "good" : "fail"}>{d.prediction.at_alert.band}</Badge> (risk score {d.prediction.at_alert.risk}).</p>}
          {d.plots.risk && <RiskPlot risk={d.plots.risk} />}
        </>)}</Example>}
      </Section>

      <Section id="forecasting" n="4" title="Forecasting: how it says what comes next, and how we check it">
        <Card title="Flowchart"><Flow steps={FLOWS.forecasting} /></Card>
        {!e ? <Loading /> : <Example ex={fc}>{(d) => (<>
          {fc?.forecast && <p><b>Forecast:</b> watch for {fc.forecast.watch} within {fc.forecast.within_min} min after {fc.forecast.after}. <b>Came true</b> at {String(fc.forecast.first_at).slice(11, 16)}; it shows up in only {Math.round(fc.forecast.base_rate * 100)}% of windows that long in the 72 h before, so this forecast carries real information.</p>}
          {d.plots.after && <AfterPlot after={d.plots.after} />}
        </>)}</Example>}
      </Section>

      <Section id="rules" n="5" title="Rules every answer follows">
        <Card><ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
          <li>Every number in an answer comes from a tool; code blocks any number, or label, that the findings do not contain.</li>
          <li>Links are "A precedes and predicts B", never "causes". Weak evidence means "no action", not a guess.</li>
          <li>Actions are proposals. A person approves or rejects; rejected actions are held back next time.</li>
          <li>Runs on this laptop with Ollama; with the AI off, every step still works on rules.</li>
        </ul></Card>
      </Section>
    </div>
  );
}
