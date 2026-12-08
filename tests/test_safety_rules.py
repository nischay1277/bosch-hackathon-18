"""Safety rules the demo relies on: the gate, the Critic, the plan check and the masking.
Run: python -m pytest -q   (no data files and no LLM needed)."""
from types import SimpleNamespace

import logpulse.agents.log_analysis as la
from logpulse.agents.investigator import check_proposal, new_severity
from logpulse.agents.tools import mask_for_llm
from logpulse.agents.validator import check_claims, check_numbers
from logpulse.ingest.parser import TemplateParser

FACTS = {"error_lines": 7, "lines": 938, "rate": 0.0263}


def test_gate_blocks_invented_numbers():
    assert check_numbers("938 lines, 7 error lines", FACTS) == []
    assert check_numbers("errors rose 70%", FACTS) == ["70%"]
    assert check_numbers("2.63% of units", FACTS) == []          # a percentage of a fact is grounded


def test_gate_blocks_unsupported_claims():
    none = {"new_event_types": 0, "error_lines": 0}
    assert check_claims("2 new event types detected", none)
    assert check_claims("an error spike", none)
    assert check_claims("no new event types and no error lines", none) == []
    assert check_claims("3 error lines", {"new_event_types": 0, "error_lines": 3}) == []


def _cmp(err=0, new=0, below=()):
    return {"error_lines": err, "new_event_types": new, "below_expected": list(below)}


def test_critic_rejects_unsupported_verdicts():
    assert check_proposal(_cmp(err=5), "downgrade")[0] is False     # cannot hide errors
    assert check_proposal(_cmp(new=1), "downgrade")[0] is False     # cannot hide new event types
    assert check_proposal(_cmp(), "escalate")[0] is False           # nothing to escalate on
    assert check_proposal(_cmp(), "downgrade")[0] is True
    assert check_proposal(_cmp(err=5), "confirm")[0] is True
    usual = {**_cmp(err=40), "expected_error_lines": 38.0}             # errors at the usual training level
    assert check_proposal(usual, "downgrade")[0] is True
    spike = {**_cmp(err=400), "expected_error_lines": 38.0}            # 10x the usual errors
    assert check_proposal(spike, "downgrade")[0] is False


def test_severity_moves_one_step_and_stays_in_range():
    assert new_severity("Medium", "escalate") == "High"
    assert new_severity("High", "escalate") == "High"
    assert new_severity("Low", "downgrade") == "Low"
    assert new_severity("Medium", "confirm") == "Medium"


def test_plan_check_adds_back_required_detectors(monkeypatch):
    class FakeLLM:                                  # an LLM that tries to run only D2
        def with_structured_output(self, _):
            return self

        def invoke(self, _):
            return SimpleNamespace(detectors=["D2"], reason="only D2")
    monkeypatch.setattr(la, "get_llm", lambda: FakeLLM())
    monkeypatch.setattr(la.T, "load_profile", lambda ds: {})
    dets, by, why = la.choose_detectors("bgl", drop=[], ask_llm=True)
    assert by == "llm" and {"D1", "D2", "D3", "D5", "LGBM"} <= set(dets) and "plan check added" in why
    dets, _, _ = la.choose_detectors("openssh", drop=["D5"])     # the Critic's drop is respected
    assert "D5" not in dets and {"D1", "D2", "D3"} <= set(dets)
    dets, by, _ = la.choose_detectors("bgl", drop=[])              # default: code decides, no LLM
    assert by == "code" and {"D1", "D2", "D3", "D5", "LGBM"} <= set(dets)


def test_hosts_and_ips_are_masked():
    assert "10.1.2.3" not in mask_for_llm("Failed password from 10.1.2.3 port 22")
    p = TemplateParser("proxifier")
    assert p.mask("www.google.com:443 open through proxy proxy.cse.cuhk.edu.hk:5070 HTTPS") == \
        "<HOST> open through proxy <HOST> HTTPS"


def test_agent_cannot_silence_an_alert():
    from logpulse.agents.investigator import apply_verdict
    assert apply_verdict("High", "downgrade", True) == ("High", True)      # goes to a human, severity kept
    assert apply_verdict("Medium", "escalate", True) == ("High", False)
    assert apply_verdict("Medium", "escalate", False) == ("Medium", False)  # Critic rejected -> unchanged


def test_gate_checks_ids_ips_and_times():
    """An id, IP, date or time the facts do not contain is blocked, even when its digits appear elsewhere."""
    from logpulse.agents.validator import check_facts, check_ids
    facts = {"lines": ["Alert A-e1f5f7bb7550fcd3 started 2005-09-20 14:30:00 on 10.250.19.102; action HW-1"]}
    ok = "A-e1f5f7bb7550fcd3 began at 14:30 on 2005-09-20 from 10.250.19.102; do HW-1."
    assert check_ids(ok, facts) == [] and check_facts(ok, facts) == []
    bad = "A-ffffffffffffffff began at 15:30 on 2005-09-21 from 10.250.99.1; do HW-7 for blk_-42."
    assert check_ids(bad, facts) == ["alert id A-ffffffffffffffff", "action id HW-7", "block id blk_-42",
                                     "IP 10.250.99.1", "date 2005-09-21", "time 15:30"]
    assert check_ids("UTF-8 text", facts) == []                  # not a runbook prefix, not an action id
