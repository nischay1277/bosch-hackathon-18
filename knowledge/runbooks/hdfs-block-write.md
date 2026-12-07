# RB-HDFS-WRITE: block write / receive failures on DataNodes
datasets: hdfs
signals: writeblock received exception, exception in receiveblock, connection reset, packetresponder, block write error, write block exception, interrupted

## Actions
- HW-1 | List the DataNodes in the failing write pipelines and check their disk and network health | impact: finds the bad node | risk: none (read only)
- HW-2 | Check under-replicated blocks (hdfs fsck / -list-corruptfileblocks) | impact: shows whether data is at risk | risk: none (read only)
- HW-3 | Decommission a DataNode that keeps failing writes | impact: the NameNode re-replicates its blocks elsewhere | risk: medium; extra network load while re-replicating

## Confidence notes
A single failed pipeline is retried by HDFS on its own. Act when the same DataNode appears in many failures.
