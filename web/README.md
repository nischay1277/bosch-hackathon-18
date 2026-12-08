# LogPulse dashboard, version B (React)

Same backend as the Streamlit app (version A, `logpulse/ui/app.py`). The look (theme, sidebar, cards, chat layout)
comes from our second team repo; the pages are rewritten for our 6 systems and our team chat (`logpulse/agents/team.py`).

## Run (two terminals, from the repo root)

```powershell
.venv\Scripts\python -m logpulse.api.web        # API on http://127.0.0.1:8010
```

```powershell
cd web; npm install; npm run dev                # UI on http://127.0.0.1:5173
```

Needs Node 18+. Ollama is optional: with `LLM_MODEL` unset every answer is worded by code.

## Pages

| Sidebar | What the mentor sees | API |
|---|---|---|
| Overview | presentation intro: what Milestone 3 shows, totals, the architecture in two flowcharts, the demo steps, one real example alert per system to run | `GET /api/examples` (from `python -m logpulse.eval.demo_examples` → `docs/demo_examples.json`), `GET /api/systems/{system}` |
| Milestone 3 · 0 · 10 real log lines | 5 lines of event A, then the lines of event B that followed (raw text from the archive) | `GET /api/m3/{system}/{alert}` |
| Milestone 3 · 1 · Correlation | A precedes and predicts B: lag, lift, Granger p, links kept / rejected by the Critic, order of events | same |
| Milestone 3 · 2 · Prediction | risk band at the alert and now; tested metrics where labels exist (BGL) | same |
| Milestone 3 · 3 · Forecasting | what to watch for within N min, checked against the log after the alert, next to how often it happens anyway | same |
| Milestone 3 · 4 · Ask the chatbot | team chat; streams the supervisor's choice, each specialist's card, then the checked answer; Approve / Reject | `POST /api/chats/{id}/stream` (server-sent events) |
| How the agents work | flowcharts: pipeline, agent team, correlation, prediction, forecasting; one real example each with its plot | same as Milestone 3 |
| Systems at risk | per system: lines, time span, how it is checked, alerts by severity, serious alerts over the whole log (bars), latest alert | `GET /api/systems`, `GET /api/systems/{system}` |
| Serious alerts | alert list per system; Ask the team | `GET /api/alerts/{system}` |

The answer text is not streamed word by word on purpose: the code gate checks every number in the whole answer
before anyone sees it. What streams is the team's work as it happens.

## Plots
Hand-built SVG (`src/plots.jsx`), no chart package. Correlation: A and B per minute around the alert. Prediction: risk score
12 h either side, with real labelled alerts as dots (BGL). Forecasting: the watched event per minute after the alert with the
forecast window shaded. Colours A = #c4931f, B = #a8481f were checked with a colour-blind palette validator on the page
background; contrast is low for A, so every plot has a legend, labels and a table next to it.
