"""HDFS raw line -> loghub event id (from the second repo's data/hdfs_pipeline.py)."""


def classify(s):
    """Raw line -> loghub event id. Checked against loghub's own counts in validation."""
    if b"addStoredBlock" in s:
        return "E26" if b"blockMap" in s else "E27" if b"Redundant" in s else "E28"
    if b"Receiving block" in s: return "E5"
    if b"PacketResponder" in s and b"dfs.DataNode$PacketResponder: Received" not in s:
        return "E11" if b"terminating" in s else "E8" if b" for block " in s and b"Interrupted" in s else "E10"
    if b"Received block" in s: return "E6" if b" src:" in s else "E9"
    if b"Deleting block" in s: return "E21"
    if b"invalidSet" in s: return "E23"
    if b"allocateBlock" in s: return "E22"
    if b"Served block" in s: return "E3"
    if b"exception while serving" in s: return "E4"
    if b"Verification succeeded" in s: return "E2"
    if b"Transmitted block" in s: return "E16"
    if b"Starting thread to transfer" in s: return "E18"
    if b"to replicate" in s: return "E25"
    if b"Unexpected error trying to delete" in s: return "E20"
    if b"writeBlock" in s: return "E7"
    if b"empty packet" in s: return "E13"
    if b"Exception in receiveBlock" in s: return "E14"
    if b"Changing block file offset" in s: return "E15"
    if b"Exception writing block" in s: return "E12"
    if b"Failed to transfer" in s: return "E17"
    if b"PendingReplicationMonitor" in s: return "E29"
    if b"already existing block" in s: return "E1"
    if b"Reopen Block" in s: return "E19"
    if b"neededReplications" in s: return "E24"
    return None
