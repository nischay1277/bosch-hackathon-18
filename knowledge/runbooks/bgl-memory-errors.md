# RB-BGL-MEMORY: memory and cache errors on compute nodes
datasets: bgl
signals: ddr error, ddr errors detected and corrected, instruction cache parity error, data tlb error interrupt, ecc, parity error, machine check

## Actions
- MEM-1 | Find the node cards with the most corrected errors in the last 24 h | impact: shows which hardware is degrading | risk: none (read only)
- MEM-2 | Drain the affected nodes from the scheduler (no new jobs) | impact: new jobs avoid failing memory | risk: medium; less capacity until repaired
- MEM-3 | Open a hardware ticket to replace the DIMM or node card if corrected errors keep rising | impact: removes the failing part | risk: low; needs a maintenance window
- MEM-4 | Re-run the affected jobs from their last checkpoint | impact: recovers lost work | risk: low

## Confidence notes
A few corrected errors are normal. Act when the count rises over hours on the same node card or turns into uncorrectable errors.
