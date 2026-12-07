# RB-BGL-FS: parallel file system (Lustre) mount failures
datasets: bgl
signals: lustre mount failed, mount failed, file system, nfs, i/o error

## Actions
- FS-1 | Check the Lustre servers' health and network from one I/O node | impact: finds whether the server or the client side is broken | risk: none (read only)
- FS-2 | Remount the file system on the failing I/O nodes | impact: jobs can read their data again | risk: medium; jobs using the mount fail
- FS-3 | Hold new jobs that need this file system until the mount is back | impact: avoids a wave of failed jobs | risk: low

## Confidence notes
If every I/O node fails at once, the server side is the likely problem: FS-2 will not help.
