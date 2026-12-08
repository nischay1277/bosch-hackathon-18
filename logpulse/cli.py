"""LogPulse command line.  Usage: python -m logpulse.cli <command> --dataset <name>"""
from __future__ import annotations

import argparse
import sys
import time

from logpulse.common import config
from logpulse.ingest.adapters import get_adapter
from logpulse.ingest.archive import LineReader
from logpulse.ingest.parser import TemplateParser


def cmd_parse(args: argparse.Namespace) -> int:
    if not args.sample:
        from logpulse.ingest.store import parse_dataset
        stats = parse_dataset(args.dataset, max_lines=args.max_lines, fresh=args.fresh)
        print({k: stats[k] for k in ("lines_read", "parsed", "header_split_pct", "seconds",
                                     "templates_learned", "templates_new_after_freeze")})
        return 0
    source = config.DATASETS[args.dataset]
    adapter = get_adapter(args.dataset)
    reader = LineReader(source, max_lines=config.SAMPLE_LINES)
    parser = TemplateParser()

    t0 = time.perf_counter()
    unparsed: list[int] = []
    first_ts = last_ts = None
    for line_no, text in reader:
        fields = adapter.split(text)
        if fields is None:
            unparsed.append(line_no)
            continue
        first_ts = first_ts or fields["ts"]
        last_ts = fields["ts"]
        parser.learn(fields["message"])
    seconds = time.perf_counter() - t0

    n = reader.lines_read
    ok = n - len(unparsed)
    templates = parser.templates()
    year_note = f"  (year not in log; {adapter.assumed_year} assumed)" if adapter.assumed_year else ""
    print(f"dataset    {args.dataset}  ({source.archive} -> {source.member}, first {config.SAMPLE_LINES:,} lines)")
    print(f"lines      {n:,} read, {ok:,} header split ({ok / max(n, 1):.2%}), {len(unparsed):,} unparsed"
          + (f" e.g. line {unparsed[0]}" if unparsed else ""))
    print(f"time       {first_ts} -> {last_ts}{year_note}")
    print(f"templates  {len(templates)}")
    print(f"seconds    {seconds:.2f}")
    if reader.truncated:
        print("WARNING    archive ended early (partial download); stopped at the last complete line")
    print("top templates (id, lines, text):")
    for template_id, text, count in templates[: args.top]:
        print(f"  T{template_id:<4} {count:>6,}  {text[:110]}")
    return 0


def cmd_units(args: argparse.Namespace) -> int:
    from logpulse.detect.features import build_units
    build_units(args.dataset)
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    from logpulse.ingest.profile import build_profile
    build_profile(args.dataset)
    return 0


def cmd_accuracy(args: argparse.Namespace) -> int:
    from logpulse.eval.parser_accuracy import hdfs_parser_accuracy
    if args.dataset != "hdfs":
        print("Parser accuracy needs official templates; only HDFS ships them in the BGSW archives.")
        return 2
    print(hdfs_parser_accuracy())
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from logpulse.agents.graph import run
    datasets = None if args.dataset == "all" else args.dataset.split(",")
    run(datasets, thread_id=args.thread)
    return 0


def cmd_detect(args: argparse.Namespace) -> int:
    from logpulse.detect.run import run_detection
    run_detection(args.dataset, args.detectors.split(",") if args.detectors else None)
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    from logpulse.eval.evaluator import evaluate
    evaluate(args.dataset)
    if args.rerun_diff:
        from logpulse.eval.rerun_diff import rerun_diff
        return 0 if rerun_diff(args.dataset)["identical"] else 1
    return 0


ASCII = str.maketrans({"→": "->", "×": "x", "≥": ">=", "·": "-", "…": "...", "–": "-", "—": "-"})


def _say(text: str = "", indent: int = 0) -> None:
    """Print in plain ASCII so any Windows terminal shows it."""
    print(" " * indent + str(text).translate(ASCII).encode("ascii", "replace").decode())


def _read_lines(args: argparse.Namespace) -> tuple[list[str], str]:
    import random
    from logpulse.agents import run10
    if args.sample:
        lines = run10.sample(args.sample, "random" if args.anywhere else "alert", 10, args.seed)
        return lines, f"10 {'consecutive lines from a random place' if args.anywhere else 'lines from a random serious alert'} in the {args.sample} log"
    if args.file:
        rows = [l.rstrip("\r\n") for l in open(args.file, encoding="utf-8", errors="replace") if l.strip()]
        if args.pick:
            rows = random.Random(args.seed).sample(rows, min(args.pick, len(rows)))
        return rows[:20], f"{'random ' if args.pick else 'the first '}{min(len(rows), 20)} lines of {args.file}"
    if args.text:
        return args.text[:20], "lines typed on the command line"
    _say("Paste log lines, then press Ctrl+Z and Enter (Windows) or Ctrl+D (Mac/Linux):")
    return [l.rstrip("\r\n") for l in sys.stdin if l.strip()][:20], "pasted lines"


def cmd_lines(args: argparse.Namespace) -> int:
    """Run any log lines through every step, Milestone 1 to 4, and print what each step found."""
    import time
    from logpulse.agents import run10
    lines, where = _read_lines(args)
    if not lines:
        _say("No lines given.")
        return 2
    t0 = time.perf_counter()
    _say(f"LogPulse on {len(lines)} lines ({where}). Every number below comes from code, not from an LLM.")
    if args.show:
        for i, l in enumerate(lines, 1):
            _say(f"{i:>2}  {l[:150]}", 2)
    sections = {"read": "MILESTONE 1  Setup and exploration", "log_analysis": "MILESTONE 2  Anomaly detection + Log analysis agent",
                "correlation": "MILESTONE 3  Correlation and prediction", "recommendation": "MILESTONE 4  Advisor"}
    rows = []
    for stage, r in run10.stream_all(lines, args.system):
        if stage in sections:
            _say()
            _say(sections[stage])
        if stage == "read":
            fits = r["detected"]["fits"]
            if fits[r["system"]] == 0:
                _say(f"Read: none of our 6 log formats fits these lines ({', '.join(f'{k} {v}' for k, v in fits.items())}).", 2)
                _say("LogPulse knows OpenSSH, BGL, HDFS, Proxifier, HealthApp and Windows logs. Nothing to analyse: stopping here.", 2)
                return 1
            else:
                _say(f"Read: {fits[r['system']]} of {len(lines)} lines fit the {r['system']} header layout "
                     f"(others: {', '.join(f'{k} {v}' for k, v in fits.items() if k != r['system'])})", 2)
        elif stage == "profile":
            _say(f"System profile: {r['file']} has {r['lines_read']:,} lines, {str(r['time_span']).split(',')[0]}, "
                 f"{r['components']} components, {r['templates_learned']} event types learned; alerts judged per "
                 f"{r['window']} {str(r['unit_type']).replace('_', ' ')}", 2)
        elif stage == "parse":
            rows = r["lines"]
        elif stage == "parser":
            _say(f"Parser: {r['says']}", 2)
            _say(f"{'#':>2}  {'time':19}  {'level':8} {'component':18} event type", 4)
            for x in rows:
                if x["fits"]:
                    _say(f"{x['n']:>2}  {(x['ts'] or '-')[:19]:19}  {str(x['level'] or '-')[:8]:8} {str(x['component'] or '-')[:18]:18} {x['event']}", 4)
                else:
                    _say(f"{x['n']:>2}  does not fit the layout", 4)
        elif stage == "log_analysis":
            _say(f"Log analysis: verdict {r['verdict'].upper()}. {r['says']}", 2)
            for k in r["kinds"]:
                tag = " NEW" if k["new"] else " rare" if k["rare"] else ""
                _say(f"- {k['event']}: {k['here']} here, {k['share_pct']}% of all lines{tag}", 4)
            a = r["inside_alert"]
            if a:
                _say(f"Inside {a['severity']} alert {a['anomaly_id']} ({a['start']}), flagged by {', '.join(a['detectors'])}", 4)
        elif stage == "explain":
            if not r["shap"]:
                _say(f"Why it fired: no SHAP, {r['why_none']}", 2)
            else:
                _say(f"Why it fired (SHAP on {r['detector']}, top 3 features that pushed the score up):", 2)
                for s in r["shap"][:3]:
                    _say(f"{s['value']:+.3f}  {s['label']}", 4)
                cf = r["counterfactual"]
                _say(f"Counterfactual: set '{cf['label']}' to its normal value {cf['to_value']} -> score {cf['new_score']} "
                     f"vs threshold {cf['threshold']}: {'back to normal' if cf['flips_to_normal'] else 'still flagged'}", 4)
        elif stage == "correlation":
            _say(f"Correlation: {r['says']}", 2)
            for l in r["links"][:3]:
                _say(f"- {l['a']} precedes and predicts {l['b']}: {l['lag_min']} min later, {l['lift']}x more often than chance", 4)
        elif stage == "prediction":
            _say(f"Prediction: {r['says']}", 2)
        elif stage == "forecasting":
            _say(f"Forecasting: {r['says']}", 2)
            for c in r["checks"]:
                _say(f"- watch for {c['watch']} within {c['within_min']} min: {'came true' if c['appeared'] else 'did not happen'}", 4)
        elif stage == "recommendation":
            _say(f"Recommendation: {r['says']}", 2)
            for a in r["actions"]:
                _say(f"- {a['action_id']}: {a['action']} (impact: {a['impact']}; risk: {a['risk']})", 4)
    _say()
    _say(f"Done in {time.perf_counter() - t0:.1f} s.")
    return 0


def not_yet(phase: str):
    def run(args: argparse.Namespace) -> int:
        print(f"'{args.command}' is not built yet ({phase}).")
        return 2
    return run


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m logpulse.cli", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str, func):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--dataset", required=True, choices=sorted(config.DATASETS))
        p.set_defaults(func=func)
        return p

    p = add("parse", "split headers + Drain3 learn/freeze/match -> Parquet (or --sample)", cmd_parse)
    p.add_argument("--sample", action="store_true", help=f"only the first {config.SAMPLE_LINES:,} lines, no output")
    p.add_argument("--top", type=int, default=10, help="how many templates to print (--sample)")
    p.add_argument("--max-lines", type=int, default=None, help="stop after this many lines")
    p.add_argument("--fresh", action="store_true", help="delete earlier output and parse from line 1")
    add("units", "sessions/windows, count table, train baseline", cmd_units)
    add("profile", "dataset profile (profile.json)", cmd_profile)
    add("accuracy", "parser grouping/parsing accuracy (HDFS)", cmd_accuracy)
    p = add("detect", "run anomaly detectors -> anomalies + evidence + SHAP + counterfactual", cmd_detect)
    p.add_argument("--detectors", default=None, help="comma list, e.g. D1,D2,D3 (default: all that fit the dataset)")
    p = add("evaluate", "precision/recall/F1/MCC (HDFS, BGL) or SYNTHETIC injected-anomaly rate", cmd_evaluate)
    p.add_argument("--rerun-diff", action="store_true", help="also run detection twice and diff (must be 0)")
    r = sub.add_parser("run", help="agents end to end (LangGraph, resumable)")
    r.add_argument("--dataset", default="all", help="'all' or comma list, e.g. openssh,bgl")
    r.add_argument("--thread", default=None, help="run id; reuse it to resume an interrupted run")
    r.set_defaults(func=cmd_run)
    q = sub.add_parser("lines", help="run any log lines through Milestones 1-4 and print every step")
    q.add_argument("--sample", choices=sorted(config.DATASETS), help="10 real lines from a random serious alert of this system")
    q.add_argument("--anywhere", action="store_true", help="with --sample: 10 lines from a random place instead of an alert")
    q.add_argument("--file", help="a log file: its first 20 lines (or --pick N random lines)")
    q.add_argument("--pick", type=int, default=0, help="with --file: pick N random lines")
    q.add_argument("--text", nargs="+", help='lines on the command line, each in quotes')
    q.add_argument("--system", choices=sorted(config.DATASETS), help="skip auto-detect")
    q.add_argument("--seed", type=int, default=None, help="same seed = same lines again")
    q.add_argument("--show", action="store_true", help="print the input lines first")
    q.set_defaults(func=cmd_lines)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
