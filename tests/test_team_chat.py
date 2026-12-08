"""Team chat (v4): supervisor + 4 specialists, memory per chat, approvals held back. Rules path only (no LLM)."""
from langgraph.checkpoint.memory import MemorySaver

from logpulse.agents import runbooks, team

ALERT = {"dataset": "openssh", "anomaly_id": "A-bd751967d5c3e51c"}


def _fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(team, "_GRAPH", team.build(MemorySaver()))
    monkeypatch.setattr(runbooks, "DECISIONS", tmp_path / "decisions.jsonl")


def test_label_check_catches_the_walkthrough_mistakes():
    facts = ["the detectors saw 602 error lines (z=3.5), 1267 lines (z=3.9).",
             "Error lines, total lines or the error RATE: score 1.26, threshold 3.5."]
    assert team.label_problems("There were 1267 error lines.", facts)
    assert team.label_problems("602 authentication failure errors were seen.", facts)
    assert not team.label_problems("The detectors saw 602 error lines and 1267 lines.", facts)


def test_alert_then_follow_up_keeps_the_alert(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    m = team.ask("c1", "Investigate this alert", "alert", ALERT, use_llm=False)
    assert m["route"] == "alert" and set(m["plan"]) == set(team.SPECIALISTS) - {"log_lookup"}
    assert ALERT["anomaly_id"] in m["evidence_ids"]
    m2 = team.ask("c1", "and what should we do about it?", use_llm=False)
    assert m2["focus"] == ALERT                       # memory: "it" is still the OpenSSH alert
    assert "recommendation" in m2["plan"]
    assert any(f["actions"] for f in m2["findings"])
    assert len(team.history("c1")) == 4               # 2 questions + 2 answers


def test_overview_question_uses_all_systems(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    m = team.ask("c2", "Which system is most at risk right now?", use_llm=False)
    assert m["focus"]["dataset"] == ""
    assert set(m["plan"]) <= {"log_analysis", "prediction"}
    assert "risk" in m["text"].lower()


def test_rejected_action_is_held_back(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    m = team.ask("c3", "How do we stop the password guessing on the login server?", use_llm=False)
    acts = [a for f in m["findings"] for a in f["actions"]]
    assert acts
    team.decide("c3", acts[0], "reject")
    m2 = team.ask("c3", "What should we do now?", use_llm=False)
    again = [a["action_id"] for f in m2["findings"] for a in f["actions"]]
    assert acts[0]["action_id"] not in again
    assert any("Held back" in line for f in m2["findings"] for line in f["lines"])
