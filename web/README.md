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
| Milestone 3 · 0 · 10 real log lines | 5 lines of event A, then the lines of event B that followed (raw text from the archive) | `GET /api/m3/{system}/{alert}` |
| Milestone 3 · 1 · Correlation | A precedes and predicts B: lag, lift, Granger p, links kept / rejected by the Critic, order of events | same |
| Milestone 3 · 2 · Prediction | risk band at the alert and now; tested metrics where labels exist (BGL) | same |
| Milestone 3 · 3 · Forecasting | what to watch for within N min, checked against the log after the alert, next to how often it happens anyway | same |
| Milestone 3 · 4 · Ask the chatbot | team chat; streams the supervisor's choice, each specialist's card, then the checked answer; Approve / Reject | `POST /api/chats/{id}/stream` (server-sent events) |
| Systems at risk, Serious alerts, How the agents work | overview of the 6 systems, alert list, the agent design | `GET /api/systems`, `GET /api/alerts/{system}` |

The answer text is not streamed word by word on purpose: the code gate checks every number in the whole answer
before anyone sees it. What streams is the team's work as it happens.
