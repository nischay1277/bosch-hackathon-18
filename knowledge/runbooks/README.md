# Runbooks

Written by the LogPulse team for the hackathon from general operations practice, one per pattern we actually
found in the six datasets. They are not Bosch procedures. Each action is a proposal: nothing executes, a human approves.

Format (parsed by `logpulse/agents/runbooks.py`):
- `# <ID>: <title>`, then `datasets:` and `signals:` lines (comma separated, matched against event names/texts)
- `## Actions`: `- <action id> | <action> | impact: <expected impact> | risk: <risk>`
- `## Confidence notes`: when the runbook does not apply

## The 12 runbooks
| File | Runbook | System |
|---|---|---|
| `bgl-ciod-job.md` | job launch failures (ciod) | BGL |
| `bgl-filesystem.md` | parallel file system (Lustre) mount failures | BGL |
| `bgl-memory-errors.md` | memory and cache errors on compute nodes | BGL |
| `bgl-node-card.md` | node card not functional or service action | BGL |
| `hdfs-block-serve-delete.md` | errors serving or deleting blocks | HDFS |
| `hdfs-block-write.md` | block write / receive failures on DataNodes | HDFS |
| `healthapp-db-write.md` | health data cannot be saved | HealthApp |
| `healthapp-step-counter.md` | step counter restarts | HealthApp |
| `proxy-connect.md` | clients cannot connect through the proxy | Proxifier |
| `ssh-bruteforce.md` | SSH brute-force login attempts | OpenSSH |
| `ssh-dns-mismatch.md` | reverse DNS does not match ("possible break-in attempt") | OpenSSH |
| `windows-cbs.md` | Windows update / package servicing failures (CBS) | Windows |

How they are used: `logpulse/agents/runbooks.py` searches them with BM25 (signals + title + actions) and abstains when
the best score is weak; the Advisor may only propose actions written here; the code gate accepts an action id only if
its prefix comes from these files. This README is skipped by the search.

The live HDFS assistant (`logpulse/livebot/`) keeps its own three HDFS runbooks in `logpulse/livebot/runbooks/`.
