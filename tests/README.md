# `tests/` – 41 pytest tests

Run from the repo root (uses the committed data and bundles, no LLM needed; some tests read the raw log archives and
fail without them):
```powershell
.venv\Scripts\python -m pytest -q tests
```

| File | Tests | What it proves |
|---|---|---|
| `test_safety_rules.py` | 8 | the gate blocks invented numbers and unsupported claims; ids, IPs and times are checked; the Critic rejects unsupported verdicts; severity moves one step and stays in range; required detectors are added back to a plan; hosts and IPs are masked; an agent cannot silence an alert |
| `test_incident_agents.py` | 5 | runbook search abstains when nothing fits; escalation must match the risk tool; the graph pauses for a human and remembers rejections; the on-call replay groups duplicates and keeps its budget; made-up anomaly ids are refused |
| `test_team_chat.py` | 4 | the label check catches the mistakes the walkthrough found; a follow-up keeps the alert; an overview question uses all systems; a rejected action is held back |
| `test_mcp_server.py` | 6 | MCP handshake and tool list; protocol errors are JSON-RPC errors; no tool can approve or execute; bad arguments return an error, not a crash; tools return facts with ids and masked IPs; an agent gets the same answer through MCP |
| `test_web_api.py` | 11 | every website endpoint: systems, alerts, Milestone 3 view, examples and plots, 10-line run, chat survives a restart, pasted-line lookup, evidence graph ranking, SHAP + counterfactual, the live run streams every stage in order, Milestone 1 dashboard endpoints |
| `test_trends.py` | 4 | the rising / steady / falling rule; a trend never reads later periods; word rules; a real system |
| `test_ui_smoke.py` | 3 | every Streamlit tab loads in both views; incident story and human decision; plain words in the simple view |
