"""HDFS_v1 (Hadoop file system). Session = block ID (blk_...) in the message; labels per block in anomaly_label.csv.

Example: 081109 203615 148 INFO dfs.DataNode$PacketResponder: PacketResponder 1 for block blk_38865049064139660 terminating
"""
import re

from logpulse.ingest.adapters import Adapter

ADAPTER = Adapter(
    name="hdfs",
    pattern=re.compile(r"^(?P<ts>\d{6} \d{6}) (?P<pid>\d+) (?P<level>\S+) (?P<component>[^:]+): (?P<message>.*)$"),
    ts_format="%y%m%d %H%M%S",
)
BLOCK_ID = re.compile(r"blk_-?\d+")
