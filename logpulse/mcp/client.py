"""Small MCP client (stdio) so our own agents can call their tools through the MCP server.

Switch on with LOGPULSE_TOOLS=mcp (the Orchestrator agent in agents/chat.py then calls every tool through
the server instead of in-process). One server process is started per Python process and reused.
"""
from __future__ import annotations

import atexit
import json
import subprocess
import sys
import threading

from logpulse.common import config


class MCPError(RuntimeError):
    pass


class MCPClient:
    def __init__(self, timeout: float = 180.0):
        self.timeout = timeout
        self._id = 0
        self._lock = threading.Lock()
        self.proc = subprocess.Popen([sys.executable, "-m", "logpulse.mcp.server"], cwd=config.REPO_ROOT,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8")
        init = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "logpulse-agents", "version": "0.3.0"}})
        self.server = init["serverInfo"]
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, msg: dict) -> None:
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict | None = None) -> dict:
        with self._lock:
            self._id += 1
            self._send({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})
            box: dict = {}
            reader = threading.Thread(target=lambda: box.setdefault("line", self.proc.stdout.readline()), daemon=True)
            reader.start()
            reader.join(self.timeout)
            if "line" not in box or not box["line"]:
                raise MCPError(f"{method}: no reply from the MCP server within {self.timeout:.0f} s")
            reply = json.loads(box["line"])
        if "error" in reply:
            raise MCPError(f"{method}: {reply['error']['message']}")
        return reply["result"]

    def tools(self) -> list[dict]:
        return self.request("tools/list")["tools"]

    def call(self, name: str, arguments: dict) -> dict:
        """Tool result as a dict; a tool error comes back as {'error': text} (same shape as in-process tools)."""
        r = self.request("tools/call", {"name": name, "arguments": arguments})
        if r.get("isError"):
            return {"error": r["content"][0]["text"]}
        return r.get("structuredContent") or json.loads(r["content"][0]["text"])

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


_CLIENT: MCPClient | None = None


def client() -> MCPClient:
    global _CLIENT
    if _CLIENT is None or _CLIENT.proc.poll() is not None:
        _CLIENT = MCPClient()
        atexit.register(_CLIENT.close)
    return _CLIENT
