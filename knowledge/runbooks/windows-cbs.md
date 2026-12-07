# RB-WIN-CBS: Windows update / package servicing failures (CBS)
datasets: windows
signals: failed to, hresult, package state not found, failed to get session package state, unrecognized packageextended attribute, reboot required, csi transaction, trustedinstaller

## Actions
- WIN-1 | Run DISM /Online /Cleanup-Image /ScanHealth, then sfc /scannow | impact: finds and repairs a corrupt component store | risk: low
- WIN-2 | Reboot if a "Reboot required" package is pending, then retry the update | impact: lets pending servicing finish | risk: low; downtime
- WIN-3 | Look up the HRESULT code in the CBS log and the update's KB article | impact: names the exact failure | risk: none (read only)

## Confidence notes
"Unrecognized packageExtended attribute" warnings are common and usually harmless on their own.
