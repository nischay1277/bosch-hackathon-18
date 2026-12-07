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

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
