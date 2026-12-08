# `data/` – pipeline outputs

`data/raw/` is not committed (raw archives are streamed in place from `LOGPULSE_RAW`, default `D:\data-bosch\BGSW`).
`data/processed/<system>/` is committed so the website, CLI and tests run without re-running the pipeline.
**Single writer:** only the pipeline (`logpulse/ingest`, `logpulse/detect`) writes here; everything else reads with
DuckDB in read-only mode. Column contracts live in `logpulse/common/schema.py`.

## `processed/<system>/` (hdfs, bgl, openssh, healthapp, proxifier, windows)
| File | Written by | Contents |
|---|---|---|
| `events/` | `cli parse` | one row per log line: line_no, ts, component, level, template_id, session_id, label, file (numbered Parquet parts) |
| `templates.parquet` | `cli parse` | event types: template_id, text, count, first_seen, plain name, category |
| `parse_stats.json`, `_done` | `cli parse` | parse timing, event types learned / new after freeze; marker that all parts finished (chunk-level resume) |
| `profile.json` | `cli profile` | format facts: lines, time span, components, levels, labels, units per split |
| `units.parquet`, `counts.parquet` | `cli units` | sessions or time windows with split (train / val / test) and baseline metrics; unit × event-type count table |
| `anomalies.parquet`, `detector_scores.parquet` | `cli detect` | alerts (id, unit, start, end, detectors, score, severity, reason, evidence ids); per-unit detector scores |
| `evidence.parquet`, `explanations.json` | `cli detect` | evidence rows (raw line ranges, templates, window stats); SHAP + counterfactual for the top 30 alerts |
| `findings.json`, `analysis.json` | `cli run` | agent findings that passed the Critic and the code gate |
| `risk.parquet` | prediction tool | risk score per time slot (BGL validated on labels; others marked unsupervised) |
| `blocks.parquet`, `lines_explorer.parquet`, `dashboard/`, `agent/` | HDFS only, added by teammate pavithra2870 (commit 24e8a96) | block-level table and Milestone 1 dashboard data (`lines_explorer.parquet` and `dashboard/` feed `logpulse/api/m1.py`) |

## Not committed (live assistant, see `.gitignore`)
| Path | How to get it |
|---|---|
| `external/HDFS_v1/HDFS.log` | unzip the HDFS_v1 archive here |
| `processed/hdfs/live.db` | `python -m logpulse.livebot.prepare` (about 3 minutes) |
| `processed/decisions.jsonl` | written by the live assistant when people accept or reject actions |

## Other folders and files
| Path | Contents |
|---|---|
| `processed/openstack/` | Milestone 1 dashboard data for OpenStack (logs, sessions, per-minute metrics, templates, `dashboard/*.json`), added in the same commit |
| `processed/agent_eval.json`, `processed/team_eval.json` | evaluation summaries from the teammate's repo (our own eval results are in `artifacts/`) |
