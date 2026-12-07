# RB-HDFS-SERVE: errors serving or deleting blocks
datasets: hdfs
signals: got exception while serving, unexpected error trying to delete block, block deletion error, block exception, blockinfo not found

## Actions
- HS-1 | Check if the block was already deleted or moved (NameNode audit log) | impact: deletion errors for already-removed blocks are harmless | risk: none (read only)
- HS-2 | Run hdfs fsck on the file that owns the block | impact: confirms whether replicas are missing | risk: none (read only)
- HS-3 | Restart the DataNode if serving errors repeat for many blocks | impact: clears a stuck transfer thread | risk: medium; its blocks are briefly unavailable

## Confidence notes
"Unexpected error trying to delete block" alone is common and usually harmless.
