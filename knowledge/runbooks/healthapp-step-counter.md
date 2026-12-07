# RB-HEALTH-STEPS: step counter restarts
datasets: healthapp
signals: restartstepcounter, setbasicstandardsteps, updatebasicrestartstepsinfo, restart, getdeviceshutdownboolean, step changed

## Actions
- HST-1 | Check whether the device rebooted or the app was killed at that time | impact: explains expected restarts | risk: none (read only)
- HST-2 | Compare step totals before and after the restart for a reset to zero | impact: shows if data was lost | risk: none (read only)
- HST-3 | Ask the app team to check the step sensor service if restarts repeat without reboots | impact: fix for a crashing service | risk: none

## Confidence notes
Restarts after a reboot are normal.
