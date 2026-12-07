# Runbooks

Written by the LogPulse team for the hackathon from general operations practice, one per pattern we actually
found in the six datasets. They are not Bosch procedures. Each action is a proposal: nothing executes, a human approves.

Format (parsed by `logpulse/agents/runbooks.py`):
- `# <ID>: <title>`, then `datasets:` and `signals:` lines (comma separated, matched against event names/texts)
- `## Actions`: `- <action id> | <action> | impact: <expected impact> | risk: <risk>`
- `## Confidence notes`: when the runbook does not apply
