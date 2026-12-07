"""Paths, dataset sources and fixed settings. Every module reads its settings from here."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

# Raw archives are read in place as streams, never extracted. Override with LOGPULSE_RAW.
RAW_DIR = Path(os.environ.get("LOGPULSE_RAW", r"D:\data-bosch\BGSW"))
PROCESSED_DIR = REPO_ROOT / "data" / "processed"  # Parquet outputs; the pipeline is the only writer
ARTIFACTS_DIR = REPO_ROOT / "artifacts"           # one bundle per dataset: Drain3 state, thresholds, models
RUNS_DIR = REPO_ROOT / "runs"                     # agent traces (JSONL) + SQLite checkpointer

SEED = 42
SPLIT = {"train": 0.6, "val": 0.2, "test": 0.2}   # chronological, per dataset
CHUNK_LINES = 200_000          # lines per Parquet part (a crashed run restarts from the last part)
TIMING_LINES = 500_000         # time this many lines, then project the full run
MAX_PROJECTED_MINUTES = 20     # above this, slice by time and record it in profile.json
SAMPLE_LINES = 2_000           # `--sample` reads only the first N lines
ASSUMED_YEAR = 2000            # OpenSSH and Proxifier timestamps have no year; leap year so 02.29 parses


@dataclass(frozen=True)
class DatasetSource:
    name: str
    archive: str                    # file name inside RAW_DIR
    member: str                     # log file inside the archive
    labelled: bool
    max_lines: int | None = None    # stop reading after this many lines (Windows)

    @property
    def path(self) -> Path:
        return RAW_DIR / self.archive


DATASETS: dict[str, DatasetSource] = {
    "hdfs": DatasetSource("hdfs", "HDFS_v1.zip", "HDFS.log", labelled=True),
    "bgl": DatasetSource("bgl", "BGL.zip", "BGL.log", labelled=True),
    "windows": DatasetSource("windows", "Windows.tar.gz", "Windows.log", labelled=False, max_lines=2_000_000),
    "healthapp": DatasetSource("healthapp", "HealthApp.tar.gz", "HealthApp.log", labelled=False),
    "openssh": DatasetSource("openssh", "SSH.tar.gz", "SSH.log", labelled=False),
    "proxifier": DatasetSource("proxifier", "Proxifier.tar.gz", "Proxifier.log", labelled=False),
}

# Extra files inside HDFS_v1.zip
HDFS_LABELS_MEMBER = "preprocessed/anomaly_label.csv"      # BlockId, Label (Normal/Anomaly)
HDFS_TEMPLATES_MEMBER = "preprocessed/HDFS.log_templates.csv"  # official templates (parser ground truth)


def processed_dir(dataset: str) -> Path:
    return PROCESSED_DIR / dataset


def artifacts_dir(dataset: str) -> Path:
    return ARTIFACTS_DIR / dataset
