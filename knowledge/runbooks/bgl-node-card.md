# RB-BGL-NODECARD: node card not functional or service action
datasets: bgl
signals: node card not functional, missing node card info, node card vpd check, endserviceaction, service action, link card, power module, node card status

## Actions
- NC-1 | Check whether a planned service action was running on this midplane at that time | impact: separates maintenance from failure | risk: none (read only)
- NC-2 | Mark the midplane unavailable in the scheduler until the node card reports normal | impact: jobs stop landing on broken hardware | risk: medium; capacity drop
- NC-3 | Run the node card diagnostics and replace the card if VPD or status checks fail again | impact: restores the midplane | risk: low; maintenance window

## Confidence notes
If a service action was planned, these messages are expected and NC-2 / NC-3 are not needed.
