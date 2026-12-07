"""MCP server: protocol, guardrails (read-only, no approvals, masked output), and agents calling tools through it."""
import json
import re

import pytest

from logpulse.mcp import server

DEMO = ("openssh", "A-bd751967d5c3e51c")
IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.])")


def rpc(method, params=None, mid=1):
    return server.handle({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})


def call(name, **args):
    return rpc("tools/call", {"name": name, "arguments": args})["result"]


def test_handshake_negotiates_version_and_lists_tools():
    r = rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
    assert r["result"]["protocolVersion"] == "2024-11-05" and r["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert rpc("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == server.PROTOCOLS[0]
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None     # notification: no reply
    assert rpc("ping")["result"] == {}
    tools = rpc("tools/list")["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"profile", "detect", "get_evidence", "explain", "causal_graph", "predict", "search_runbooks"} <= names
    assert all(t["inputSchema"]["type"] == "object" and t["description"] for t in tools)


def test_protocol_errors_are_jsonrpc_errors():
    assert rpc("no/such/method")["error"]["code"] == -32601
    assert rpc("tools/call", {"name": "approve_action", "arguments": {}})["error"]["code"] == -32602
    assert server.handle({"id": 3, "method": "ping"})["error"]["code"] == -32600            # missing jsonrpc 2.0


def test_no_tool_can_approve_or_execute():
    names = " ".join(t["name"] for t in server.TOOLS)
    assert not re.search(r"approve|execute|resume|decide|delete|write", names)


def test_bad_arguments_return_iserror_not_a_crash():
    assert call("predict", dataset="nope")["isError"]
    r = call("explain", dataset=DEMO[0], anomaly_id="A-1234abcd")          # made-up id
    assert r["isError"] and "no anomaly" in r["content"][0]["text"]
    assert call("profile")["isError"]                                      # missing dataset
    assert call("detect", dataset="bgl", colour="red")["isError"]          # unknown argument


def test_tools_return_facts_with_ids_and_mask_ips():
    det = call("detect", dataset="bgl", limit=3)
    assert not det["isError"] and len(det["structuredContent"]["latest_high"]) == 3
    ev = call("get_evidence", dataset=DEMO[0], id=DEMO[1])
    text = ev["content"][0]["text"]
    assert not ev["isError"] and json.loads(text)["evidence"]
    assert not IPV4.search(text)                                           # hard rule 8: no raw IPs leave
    cg = call("causal_graph", dataset=DEMO[0], anomaly_id=DEMO[1])["structuredContent"]
    for link in cg["links"]:
        assert link["p_value"] < 0.01 and link["lift"] >= 1.5 and "precedes and predicts" in link["reads"]
    pr = call("predict", dataset="bgl")["structuredContent"]
    assert pr["band"] in ("Incident now", "High", "Medium", "Low")
    assert call("predict", dataset="hdfs")["structuredContent"]["available"] is False


def test_agent_calls_tools_through_mcp_and_gets_the_same_answer(monkeypatch, tmp_path):
    monkeypatch.setenv("LOGPULSE_RUN_INDEX", str(tmp_path / "threads.jsonl"))   # the server process inherits it
    from logpulse.agents import chat
    from logpulse.mcp.client import client
    c = client()
    assert c.server["name"] == "logpulse" and len(c.tools()) == len(server.TOOLS)
    qs = ["Which system is most at risk right now?", "What should I do about the SSH attacks?"]
    local = [chat.ask(q, use_llm=False)["answer"] for q in qs]
    monkeypatch.setenv("LOGPULSE_TOOLS", "mcp")
    via = [chat.ask(q, use_llm=False) for q in qs]
    assert [v["answer"] for v in via] == local and all(v["tools_via"] == "mcp" for v in via)
