"""Trend analysis: the status rule, no peeking at later periods, and one real system end to end."""
from logpulse.detect.trends import RESTART, TIMEOUT, status, trends


def test_status_rule():
    logs = [True] * 30
    assert status([10] * 24 + [40] * 6, logs, 29)["state"] == "rising"
    assert status([40] * 24 + [10] * 6, logs, 29)["state"] == "falling"
    assert status([10] * 30, logs, 29)["state"] == "steady"
    assert status([0] * 30, logs, 29)["state"] == "none"
    assert status([10] * 30, logs, 10)["state"] == "short"
    assert status([0] * 24 + [2] * 6, logs, 29)["state"] == "steady"          # tiny change: not "rising"


def test_status_never_reads_later_periods():
    values = [3, 9, 1, 20] * 10
    logs = [True] * len(values)
    for i in range(len(values)):
        assert status(values, logs, i) == status(values[: i + 1], logs[: i + 1], i)


def test_word_rules():
    assert RESTART.search("ciodb has been restarted.") and RESTART.search("service is shutting down")
    assert not RESTART.search("Exec: Reboot required for Package") and not RESTART.search("restartStepCount=3")
    assert TIMEOUT.search("java.net.SocketTimeoutException") and TIMEOUT.search("connection timed out")
    assert not TIMEOUT.search("runtime output")


def test_real_system():
    d = trends("proxifier")
    assert len(d["rows"]) <= 241 and d["rows"][0]["lines"] > 0
    for key, m in d["metrics"].items():
        assert len(m["status"]) == len(d["rows"])
        assert m["total"] == sum(r[key] for r in d["rows"])
