"""The JSON API behind the React dashboard (web/): systems, alerts and the Milestone 3 view on the OpenSSH demo alert."""
from starlette.testclient import TestClient

from logpulse.api.web import app

DEMO = "A-bd751967d5c3e51c"


def test_systems_and_alerts():
    c = TestClient(app)
    s = c.get("/api/systems").json()
    assert len(s["systems"]) == 6
    a = c.get("/api/alerts/openssh").json()
    assert a["alerts"][0]["anomaly_id"] == DEMO           # the rehearsed demo alert comes first
    assert c.get("/api/alerts/nope").status_code == 404


def test_milestone3_view():
    d = TestClient(app).get(f"/api/m3/openssh/{DEMO}").json()
    links = d["correlation"]["links"]
    assert links and all(l["p_value"] < 0.01 and l["lift"] >= 1.5 for l in links)
    assert all("precedes and predicts" in x for x in d["correlation"]["lines"][:len(links[:3])])
    assert len(d["ten_lines"]["lines"]) == 10 and {l["role"] for l in d["ten_lines"]["lines"]} == {"A", "B"}
    assert d["forecast"]["checks"] and all("base_rate" in f for f in d["forecast"]["checks"])


def test_system_detail_covers_whole_log():
    c = TestClient(app)
    w = c.get("/api/systems/windows").json()
    assert w["high"] == 6 and len(w["series"]) > 20            # every day of the log, quiet days as 0
    assert sum(s["n"] for s in w["series"]) == w["high"]
    assert c.get("/api/systems/hdfs").json()["unit"].startswith("block sessions")


def test_examples_and_plots():
    c = TestClient(app)
    ex = c.get("/api/examples").json()["examples"]
    assert ex["openssh"]["anomaly_id"] == DEMO
    p = c.get(f"/api/m3/openssh/{DEMO}").json()["plots"]
    assert p["pair"]["rows"] and p["risk"]["rows"] and p["after"]["rows"]


def test_run_ten_lines_end_to_end():
    c = TestClient(app)
    lines = c.get("/api/sample/proxifier?kind=alert").json()["lines"]
    assert len(lines) == 10
    r = c.post("/api/run10", json={"lines": lines}).json()     # no system given: auto-detected
    assert r["system"] == "proxifier"
    assert set(r["steps"]) == {"parser", "log_analysis", "correlation", "prediction", "forecasting", "recommendation"}
    assert all(l["p_value"] < 0.01 and l["lift"] >= 1.5 for l in r["steps"]["correlation"]["links"])
    assert c.post("/api/run10", json={"lines": []}).status_code == 400


def test_chat_survives_restart():
    from logpulse.api import web
    c = TestClient(app)
    cid = c.post("/api/chats", json={}).json()["id"]
    web.CHATS.clear()                                          # what a server restart does to the chat list
    assert c.get(f"/api/chats/{cid}").status_code == 200
    assert c.get("/api/chats/not-a-chat").status_code == 404


def test_chat_log_lookup_pasted_line():
    """A log line pasted into the chat is parsed, matched to its system and alert, and the chat keeps that focus."""
    from logpulse.agents import run10, team
    line = run10.sample("openssh", "alert", seed=5)[0]
    logs, rest, ds = team._pasted("what is this log? " + line)
    assert ds == "openssh" and logs == [line] and rest == "what is this log?"
    assert team._pasted("why is BGL failing?")[0] == []
    cid = team.new_chat_id()
    m = team.ask(cid, "what is this log? " + line, use_llm=False)
    m = m["messages"][-1] if "messages" in m else m
    assert m["route"] == "log lines" and m["plan"][0] == "log_lookup"
    assert m["focus"]["dataset"] == "openssh" and m["focus"]["anomaly_id"].startswith("A-")
    look = m["findings"][0]
    assert look["agent"] == "log_lookup" and "Failed Login Attempt" in look["lines"][0]


def test_evidence_graph_root_cause_ranking():
    """Root-cause ranking: links it starts x earliness; on the BGL demo alert the first node card failure ranks first."""
    from logpulse.xai.rootcause import rank
    links = [{"cause": "A", "effect": "B", "lift": 3, "lag_min": 1}, {"cause": "A", "effect": "C", "lift": 2, "lag_min": 2},
             {"cause": "B", "effect": "C", "lift": 4, "lag_min": 1}]
    events = [{"event_id": "A", "first_seen": "t0", "first_line": "f:10"}, {"event_id": "B", "first_seen": "t0", "first_line": "f:12"},
              {"event_id": "C", "first_seen": "t1", "first_line": "f:5"}]
    g = rank(links, events)
    assert [n["id"] for n in g["nodes"]] == ["A", "B", "C"] and g["root"]["id"] == "A" and g["nodes"][2]["score"] == 0
    r = TestClient(app).get("/api/graph/bgl/A-e1f5f7bb7550fcd3").json()
    assert r["root"]["name"] == "Node Card Not Functional" and len(r["edges"]) == 4


def test_explain_shap_and_counterfactual():
    """SHAP + counterfactual for any alert: computed with the frozen detector when the pipeline did not store it;
    systems with no model detector (OpenSSH) say why there is none."""
    import pandas as pd
    r = TestClient(app).get("/api/explain/bgl/A-e1f5f7bb7550fcd3").json()
    assert r["detector"] == "LGBM" and len(r["shap"]) == 5 and r["shap"][0]["value"] > 0
    assert r["counterfactual"]["flips_to_normal"] and r["counterfactual"]["new_score"] < r["counterfactual"]["threshold"]
    aid = pd.read_parquet("data/processed/openssh/anomalies.parquet", columns=["anomaly_id"]).iloc[0, 0]
    r = TestClient(app).get(f"/api/explain/openssh/{aid}").json()
    assert r["shap"] == [] and "model detectors" in r["why_none"]
    assert TestClient(app).get("/api/explain/bgl/A-nope").status_code == 404


def test_live_run_streams_every_stage_in_order():
    """The live page: Milestone 1 -> 3 stages stream one by one, in order, ending with done."""
    import json
    c = TestClient(app)
    lines = c.get("/api/sample/openssh?kind=alert&seed=3").json()["lines"]
    assert lines == c.get("/api/sample/openssh?kind=alert&seed=3").json()["lines"]       # same seed, same example
    body = c.post("/api/live", json={"lines": lines}).text
    stages = [json.loads(p[6:])["stage"] for p in body.split("\n\n") if p.startswith("data: ")]
    assert stages == ["read", "profile", "parse", "parser", "log_analysis", "explain", "correlation", "prediction",
                      "forecasting", "recommendation", "done"]
    assert c.post("/api/live", json={"lines": []}).status_code == 400


def test_milestone1_dashboard_endpoints():
    """The Milestone 1 dashboard (OpenStack + HDFS): every section loads, the log explorers filter."""
    from logpulse.api.m1 import HDFS_SECTIONS, SECTIONS
    c = TestClient(app)
    assert all(c.get(f"/api/m1/section/{s}").status_code == 200 for s in SECTIONS)
    assert all(c.get(f"/api/m1/hdfs/section/{s}").status_code == 200 for s in HDFS_SECTIONS)
    r = c.get("/api/m1/logs?level=ERROR&limit=5").json()
    assert r["total"] > 0 and len(r["rows"]) <= 5 and all(x["level"] == "ERROR" for x in r["rows"])
    assert c.get("/api/m1/hdfs/logs?failed=true&limit=2").json()["total"] > 0
    assert c.get("/api/m1/section/nope").status_code == 404
