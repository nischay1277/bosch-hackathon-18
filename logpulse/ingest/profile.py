"""profile.json per dataset: format facts, components, levels, event types, labels, units. Read-only on Parquet."""
from __future__ import annotations

import json

import duckdb

from logpulse.common import config
from logpulse.detect.features import events_sql
from logpulse.ingest.parser import NEW_TEMPLATE_OFFSET


def build_profile(dataset: str, log=print) -> dict:
    out, art = config.processed_dir(dataset), config.artifacts_dir(dataset)
    stats = json.loads((out / "parse_stats.json").read_text())
    baseline = json.loads((art / "baseline.json").read_text()) if (art / "baseline.json").exists() else {}
    con = duckdb.connect()
    con.execute(f"CREATE VIEW ev AS {events_sql(dataset)}")
    tpl = f"read_parquet('{(out / 'templates.parquet').as_posix()}')"
    first, last, n = con.execute("SELECT min(ts), max(ts), count(*) FROM ev").fetchone()
    comps = con.execute("SELECT component, count(*) n FROM ev GROUP BY 1 ORDER BY n DESC").fetchall()
    levels = dict(con.execute("SELECT level, count(*) FROM ev GROUP BY 1 ORDER BY 2 DESC").fetchall())
    flags = con.execute("SELECT sum(is_error::INT), sum(is_warn::INT), sum(is_new::INT) FROM ev").fetchone()
    cats = dict(con.execute(f"SELECT category, sum(count) FROM {tpl} GROUP BY 1 ORDER BY 2 DESC").fetchall())
    top = con.execute(f"SELECT template_id, text, count, category FROM {tpl} ORDER BY count DESC LIMIT 10").fetchall()
    profile = {
        "dataset": dataset, "archive": config.DATASETS[dataset].archive, "file": config.DATASETS[dataset].member,
        "labelled": config.DATASETS[dataset].labelled,
        "lines_read": stats["lines_read"], "total_lines_in_file": stats["total_lines_in_file"], "events": n,
        "time_from": str(first), "time_to": str(last), "time_span": str(last - first),
        "header_split_pct": stats["header_split_pct"], "unparsed": stats["unparsed"], "continuation": stats["continuation"],
        "unparsed_rate_pct": round(100 * stats["unparsed"] / max(stats["lines_read"], 1), 4),
        "parse_seconds": stats["seconds"], "lines_per_sec": stats["lines_per_sec"],
        "projected_minutes": stats["projected_minutes"], "sliced_at_line": stats["sliced_at_line"],
        "archive_truncated": stats["archive_truncated"], "max_lines": stats["max_lines"],
        "year_assumed": stats["year_assumed"], "layout_source": stats["layout_source"],
        "components": len(comps), "top_components": [{"component": c, "lines": k} for c, k in comps[:5]],
        "levels": levels, "error_lines": int(flags[0] or 0), "warn_lines": int(flags[1] or 0),
        "new_template_lines": int(flags[2] or 0),
        "templates_learned": stats["templates_learned"], "templates_new_after_freeze": stats["templates_new_after_freeze"],
        "lines_by_category": {k: int(v) for k, v in cats.items()},
        "top_templates": [{"template_id": t, "text": x, "lines": c, "category": k} for t, x, c, k in top],
        "unit_type": baseline.get("unit_type"), "window": baseline.get("window"),
        "units_per_split": baseline.get("units_per_split"),
    }
    if config.DATASETS[dataset].labelled:
        lab = con.execute("SELECT avg(label::DOUBLE), sum(label) FROM ev WHERE label IS NOT NULL").fetchone()
        profile["label_ratio_lines"] = round(float(lab[0] or 0), 5)
        units = f"read_parquet('{(out / 'units.parquet').as_posix()}')"
        if (out / "units.parquet").exists():
            profile["anomaly_ratio_by_split"] = {s: round(float(r), 5) for s, r in con.execute(
                f"SELECT split, avg(label::DOUBLE) FROM {units} GROUP BY 1").fetchall()}
    (out / "profile.json").write_text(json.dumps(profile, indent=2, default=str))
    log(f"[{dataset}] profile: {n:,} events, {profile['components']} components, "
        f"{stats['templates_learned']}+{stats['templates_new_after_freeze']} templates, {profile['time_span']}")
    return profile
