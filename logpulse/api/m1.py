"""Milestone 1 dashboard API: the team's OpenStack and HDFS data exploration (read-only).

Serves the JSON sections and log explorers that the team's pipeline wrote to data/processed/openstack/ and
data/processed/hdfs/ (dashboard/*.json, logs.parquet, lines_explorer.parquet). Same answers as the team's FastAPI
endpoints, under /api/m1/ so they do not clash with ours. Nothing here writes.
"""
from __future__ import annotations

import json
from functools import lru_cache

import pandas as pd
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from logpulse.common import config

OPENSTACK = config.REPO_ROOT / "data" / "processed" / "openstack"
HDFS = config.REPO_ROOT / "data" / "processed" / "hdfs"
SECTIONS = ["overview", "insights", "quality", "services", "templates", "timeline", "latency",
            "incidents", "lifecycle", "sessions", "anomalies", "evaluation"]
HDFS_SECTIONS = ["overview", "timeline", "events", "failures", "nodes", "quality", "insights"]
LOG_COLS = ["timestamp", "source", "service", "component", "level", "instance_id", "request_id",
            "template_id", "message", "http_status", "resp_time", "line_no"]


def _err(msg: str, code: int) -> JSONResponse:
    return JSONResponse({"detail": msg}, status_code=code)


@lru_cache(maxsize=None)
def _section(folder: str, name: str) -> dict:
    return json.loads(((OPENSTACK if folder == "openstack" else HDFS) / "dashboard" / f"{name}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _logs() -> pd.DataFrame:
    return pd.read_parquet(OPENSTACK / "logs.parquet", columns=LOG_COLS)


@lru_cache(maxsize=1)
def _hdfs_lines() -> pd.DataFrame:
    return pd.read_parquet(HDFS / "lines_explorer.parquet")


def _records(df: pd.DataFrame) -> list:
    if "timestamp" in df.columns:
        df = df.astype({"timestamp": str})
    return json.loads(df.to_json(orient="records"))


def _page(d: pd.DataFrame, q) -> dict:
    limit, offset = min(int(q.get("limit", 200)), 2000), int(q.get("offset", 0))
    return {"total": int(len(d)), "offset": offset, "rows": _records(d.iloc[offset:offset + limit])}


async def section(request: Request):
    name = request.path_params["name"]
    if name not in SECTIONS:
        return _err(f"unknown section '{name}'", 404)
    return JSONResponse(_section("openstack", name))


async def hdfs_section(request: Request):
    name = request.path_params["name"]
    if name not in HDFS_SECTIONS:
        return _err(f"unknown section '{name}'", 404)
    return JSONResponse(_section("hdfs", name))


async def vm(request: Request):
    iid = request.path_params["iid"]
    rows = [r for r in _section("openstack", "sessions")["rows"] if r["instance_id"] == iid]
    if not rows:
        return _err("VM not found", 404)
    lines = _logs()[_logs()["instance_id"] == iid].sort_values("timestamp")
    return JSONResponse({"session": rows[0], "lines": _records(lines)})


async def logs(request: Request):
    q, d = request.query_params, _logs()
    if q.get("source"):
        d = d[d["source"] == q["source"]]
    if q.get("level"):
        d = d[d["level"].isin(q["level"].split(","))]
    if q.get("service"):
        d = d[d["service"] == q["service"]]
    if q.get("template_id"):
        d = d[d["template_id"] == q["template_id"]]
    if q.get("start"):
        d = d[d["timestamp"] >= pd.Timestamp(q["start"])]
    if q.get("end"):
        d = d[d["timestamp"] < pd.Timestamp(q["end"])]
    if q.get("q"):
        d = d[d["message"].str.contains(q["q"], case=False, regex=False, na=False)]
    return JSONResponse(_page(d, q))


async def hdfs_logs(request: Request):
    q, d = request.query_params, _hdfs_lines()
    for col in ("level", "event", "block"):
        if q.get(col):
            d = d[d[col] == q[col]]
    if q.get("failed") in ("true", "false"):
        d = d[d["failed"] == (q["failed"] == "true")]
    if q.get("q"):
        d = d[d["message"].str.contains(q["q"], case=False, regex=False, na=False)]
    return JSONResponse(_page(d, q))


ROUTES = [Route("/api/m1/section/{name}", section), Route("/api/m1/hdfs/section/{name}", hdfs_section),
          Route("/api/m1/vm/{iid}", vm), Route("/api/m1/logs", logs), Route("/api/m1/hdfs/logs", hdfs_logs)]
