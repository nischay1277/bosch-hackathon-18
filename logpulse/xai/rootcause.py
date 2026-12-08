"""Root-cause ranking on one alert's evidence graph (stretch goal: "root cause with an evidence graph").

Nodes = the event types in the links the Critic kept for this alert. Edges = those links, "A precedes and predicts B",
each with its lag, lift and p-value. Each node carries its evidence: count in the alert vs expected, and the first raw
log line (file:line) where it appeared in the alert window.

Score = links it starts x earliness. Earliness is 1 for the event type that appeared first in the window (by time,
then by line number) down to 1/N for the last. The top node is the root-cause CANDIDATE: where to look first.
It is a ranking, not proof of cause; the wording stays "precedes and predicts".
"""


def _first(e: dict | None):
    if not e:
        return ("9999", 10 ** 12)
    try:
        line = int(str(e.get("first_line") or "").rsplit(":", 1)[-1])
    except ValueError:
        line = 10 ** 12
    return (str(e.get("first_seen") or "9999"), line)


def rank(links: list[dict], events: list[dict]) -> dict:
    ev = {e["event_id"]: e for e in events}
    names = {}
    for l in links:
        names[l["cause"]], names[l["effect"]] = l.get("cause_name") or l["cause"], l.get("effect_name") or l["effect"]
    ids = list(names)
    order = sorted(ids, key=lambda i: _first(ev.get(i)))
    n = len(order)
    nodes = []
    for i in ids:
        e, pos = ev.get(i, {}), order.index(i)
        starts = [l for l in links if l["cause"] == i]
        early = round((n - pos) / n, 3)
        nodes.append({"id": i, "name": names[i], "order": pos + 1, "earliness": early,
                      "starts": len(starts), "receives": sum(l["effect"] == i for l in links),
                      "score": round(len(starts) * early, 3), "max_lift": max([l["lift"] for l in starts], default=None),
                      "first_seen": e.get("first_seen"), "first_line": e.get("first_line"),
                      "during": e.get("during"), "expected": e.get("expected_during"), "new": e.get("new_type")})
    nodes.sort(key=lambda x: (-x["score"], -(x["max_lift"] or 0), x["order"]))
    for k, x in enumerate(nodes, 1):
        x["rank"] = k
    root = nodes[0] if nodes and nodes[0]["score"] > 0 else None
    edges = [{"from": l["cause"], "to": l["effect"], "lag_min": l.get("lag_min"), "lift": l.get("lift"),
              "p_value": l.get("p_value")} for l in links]
    return {"nodes": nodes, "edges": edges, "root": root,
            "rule": "score = links it starts x earliness (1 = appeared first in the alert window); a candidate, not proof"}
