# RB-BGL-CIOD: job launch failures (ciod)
datasets: bgl
signals: ciod, error loading, invalid or missing program image, login failed, no such file or directory, permission denied, ciostream socket, error reading message prefix

## Actions
- CIOD-1 | Check the job's program path and file permissions on the I/O node | impact: most "invalid or missing program image" errors are wrong paths | risk: none (read only)
- CIOD-2 | Check that the user's home / project file system is mounted on the I/O nodes | impact: "No such file or directory" at login often means a missing mount | risk: none (read only)
- CIOD-3 | Restart ciod on the affected I/O node if socket errors repeat | impact: restores job launch | risk: medium; running jobs on that I/O node may fail

## Confidence notes
One user's typo looks like this too. It is an incident when many jobs or users fail at the same time.
