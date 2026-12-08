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
