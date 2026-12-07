"""Data contracts. Frozen in Phase 0: ask the team before changing anything in this file."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# ---- Parquet tables in data/processed/<dataset>/ (column order is the contract) ----
EVENTS_COLUMNS = ["line_no", "ts", "component", "level", "template_id", "session_id", "label", "file"]
TEMPLATES_COLUMNS = ["template_id", "text", "count", "first_seen", "name", "category", "named_by"]
UNITS_COLUMNS = ["unit_id", "unit_type", "start", "end", "n_lines", "n_error", "n_warn",
                 "n_new_templates", "label", "split"]
# counts.parquet is wide: unit_id + one column per template_id
ANOMALIES_COLUMNS = ["anomaly_id", "unit_id", "start", "end", "detectors", "score", "severity",
                     "reason", "evidence_ids"]
EVIDENCE_COLUMNS = ["evidence_id", "kind", "ref", "summary"]

Severity = Literal["High", "Medium", "Low"]
EvidenceKind = Literal["log_lines", "template", "window_stats", "shap", "counterfactual"]
NamedBy = Literal["llm", "rules", "none"]
UnitType = Literal["session", "window"]
Split = Literal["train", "val", "test"]


# ---- Objects that tools hand to agents ----
class Evidence(BaseModel):
    evidence_id: str
    kind: EvidenceKind
    ref: str          # file + line range, or the query that reproduces it
    summary: str


class Anomaly(BaseModel):
    anomaly_id: str
    unit_id: str
    start: datetime
    end: datetime
    detectors: list[str]
    score: float
    severity: Severity
    reason: str
    evidence_ids: list[str]


class ShapItem(BaseModel):
    feature: str      # template_id or metric name
    value: float      # SHAP contribution to the score


class Counterfactual(BaseModel):
    feature: str
    from_value: float
    to_value: float
    flips_to_normal: bool


class AnomalyReport(BaseModel):
    """What every detection tool returns. Day 2 adds causal + prediction."""
    dataset: str
    anomaly: Anomaly
    evidence: list[Evidence]
    shap_top_k: list[ShapItem] = Field(default_factory=list)
    counterfactual: Counterfactual | None = None


class Findings(BaseModel):
    """findings.json. Every number in here must also exist in the facts the tools produced."""
    dataset_profile: dict
    top_anomalies: list[AnomalyReport]
    early_signals: list[str]
    affected_components: list[str]
    evaluation: dict
    generated_by: Literal["llm", "rules"]
