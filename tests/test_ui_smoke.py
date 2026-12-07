"""Dashboard smoke tests (headless Streamlit): every tab in both views, and the incident flow end to end."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from logpulse.agents import incident, runbooks
from logpulse.ui import theme as T

APP = str(Path(__file__).resolve().parents[1] / "logpulse" / "ui" / "app.py")


@pytest.fixture
def at(tmp_path, monkeypatch):
    monkeypatch.setattr(runbooks, "DECISIONS", tmp_path / "decisions.jsonl")       # keep the demo logs clean
    monkeypatch.setattr(incident, "RUN_INDEX", tmp_path / "threads.jsonl")
    return AppTest.from_file(APP, default_timeout=300).run()


def test_every_tab_loads_in_both_views(at):
    assert not at.exception
    for tech in (False, True):
        at.toggle(key="tech").set_value(tech).run()
        tabs = at.radio(key="nav_page").options
        assert len(tabs) == (9 if tech else 5)
        for name in tabs:
            at.radio(key="nav_page").set_value(name).run()
            assert not at.exception, (tech, name, [e.value for e in at.exception])


def test_incident_story_and_human_decision(at):
    at.toggle(key="tech").set_value(True).run()
    at.radio(key="nav_page").set_value("Investigate an alert").run()
    at.checkbox[0].uncheck().run()                                   # rules path: fast and deterministic
    [b for b in at.button if b.label == "Investigate this alert"][0].click().run()
    at.toggle(key="tech").set_value(False).run()
    heads = [m.value for m in at.markdown if m.value.startswith("####")]
    assert heads[:4] == ["#### What happened", "#### How it unfolded", "#### What to expect next", "#### What we recommend"]
    choice = [r for r in at.radio if r.key and r.key.startswith("d_")][0]
    choice.set_value("Reject").run()
    [b for b in at.button if b.label == "Send my decisions"][0].click().run()
    assert not at.exception and "1 rejected" in at.success[0].value
    assert runbooks.DECISIONS.exists() and '"decision": "reject"' in runbooks.DECISIONS.read_text()


def test_plain_words():
    assert T.plain_reason("D3: 602 error lines (z=3.5), 1267 lines (z=3.9)") == "602 error messages, far more than usual"
    assert T.plain_reason("D1: 5 new event types; D2: event-mix distance 0.595 (limit 0.293)") == \
        "5 kinds of message never seen before, an unusual mix of messages"
    assert T.plain_reason("D3: 0 error lines (z=0.0), 269 lines (z=36.0)") == "269 messages, far more than usual"
    assert T.measured_plain("unsupervised risk (no labels, NOT validated)").startswith("Estimate")
    assert T.measured_plain("supervised (labelled alerts)").startswith("Forecast tested")
    assert set(T.NAME) == {"bgl", "hdfs", "openssh", "proxifier", "healthapp", "windows"}
