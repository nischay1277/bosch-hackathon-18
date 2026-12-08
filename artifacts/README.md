# `artifacts/` – frozen bundles and evaluation results

## `<system>/` – one bundle per system (never pooled)
Every tool takes `dataset=` and loads only that system's bundle, so a model trained on one log never judges another.

| File | Contents |
|---|---|
| `layout.json` | header layout chosen by the Parser agent (or the built-in adapter), reused on reruns |
| `drain3_state.pkl`, `train_templates.json`, `template_names.json` | frozen Drain3 parser learned on the train period, its event types and their plain names |
| `baseline.json`, `thresholds.json` | train baseline per unit; detector thresholds chosen on validation, then frozen |
| `detectors.pkl` | trained detectors (IsolationForest; LightGBM on HDFS and BGL), used for SHAP and counterfactuals |
| `predictor.pkl`, `predictor.json` | risk model and its validation numbers |
| `evaluation.json` | precision / recall / F1 / MCC (labelled) or SYNTHETIC injected-anomaly rates (unlabelled) |
| `facts.json`, `line_count.json` | facts the Log Analysis run gave its agent and the code gate; line count of the raw file |
| `agent_eval_*.json` | Log Analysis agent evaluation per model |

## Top-level results
| File | Produced by |
|---|---|
| `rerun_diff.json` | `logpulse/eval/rerun_diff.py`: determinism check, 0 rows differ on all 6 systems |
| `team_eval_ollama_qwen2.5_7b.json`, `team_eval_rules.json` | `logpulse/eval/team_eval.py` with the LLM and on the rules path |
| `incident_eval_*.json` | `logpulse/eval/incident_eval.py` per model |
| `chat_eval_qwen2.5-7b.json` | `logpulse/eval/chat_eval.py` |
| `walkthrough.json` | `logpulse/eval/walkthrough.py` |
| `demo_samples.json` | fixed demo samples used by the walkthrough and the Streamlit app |
