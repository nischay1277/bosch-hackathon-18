"""Guardrails of the incident-response graph (rules path: no LLM needed)."""
import pandas as pd

from logpulse.agents import incident, runbooks
from logpulse.agents.incident import _allowed_escalate, resume_incident, start_incident
from logpulse.common import config


def test_runbook_search_abstains_when_nothing_fits():
    assert runbooks.search_runbooks("kernel panic", "bgl")["abstain"] is True
    r = runbooks.search_runbooks("Authentication Failure Too Many Failures Failed Login Attempt", "openssh")
    assert r["abstain"] is False and r["results"][0]["runbook_id"] == "RB-SSH-BRUTEFORCE"


def test_escalation_must_match_risk_or_severity():
    assert _allowed_escalate("High", "Low", []) is True
    assert _allowed_escalate("Medium", "High", []) is True
    assert _allowed_escalate("Low", "Low", [{"cause": "T1"}]) is False
    assert _allowed_escalate("Medium", "Low", []) is False


def test_graph_pauses_for_a_human_and_remembers_rejections(tmp_path, monkeypatch):
    monkeypatch.setattr(runbooks, "DECISIONS", tmp_path / "decisions.jsonl")
    monkeypatch.setattr(incident, "RUN_INDEX", tmp_path / "threads.jsonl")      # keep the demo run list clean
    a = pd.read_parquet(config.processed_dir("openssh") / "anomalies.parquet")
    aid = a[a["severity"] == "High"].sort_values("start").iloc[0]["anomaly_id"]
    tid, st, waiting = start_incident("openssh", aid, use_llm=False)
    assert waiting and st["proposals"], "Advisor must propose and the graph must wait for approval"
    assert all(s["by"] != "llm" for s in st["steps"])
    first = st["proposals"][0]["action_id"]
    done = resume_incident(tid, {first: {"decision": "reject", "note": "test"}})
    assert done["decisions"][0]["decision"] == "reject"
    _, st2, _ = start_incident("openssh", aid, use_llm=False)
    assert first in [w["action_id"] for w in st2["withheld"]], "a rejected action must be withheld next time"
    assert first not in [p["action_id"] for p in st2["proposals"]]
    for link in st2["chain"]:
        assert link["significant"] and link["p_value"] < 0.01 and link["lift"] >= 1.5


def test_oncall_replay_groups_and_respects_budget(tmp_path, monkeypatch):
    from logpulse.agents.oncall import busiest_period, replay
    monkeypatch.setattr(runbooks, "DECISIONS", tmp_path / "decisions.jsonl")
    monkeypatch.setattr(incident, "RUN_INDEX", tmp_path / "threads.jsonl")      # keep the demo run list clean
    evs = list(replay("hdfs", busiest_period("hdfs"), hours=1, max_investigations=1, use_llm=False))
    end = evs[-1]
    assert end["kind"] == "end" and end["stats"]["investigated"] == 1
    assert end["stats"]["attached"] + end["stats"]["queued"] > 0      # no duplicate investigations


def test_orchestrator_refuses_made_up_anomaly_ids():
    from logpulse.agents.chat import _check_call
    ds, why = _check_call("explain_anomaly", "bgl", "A-1234abcd", "Which system is most at risk?", [])
    assert why, "an id the agent never saw must be refused"
    ds, why = _check_call("investigate_incident", "bgl", "A-bd751967d5c3e51c", "Investigate A-bd751967d5c3e51c", [])
    assert not why and ds == "openssh", "a real id from the question is allowed and its system is looked up by code"
