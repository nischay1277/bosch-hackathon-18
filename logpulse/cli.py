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
        print("Full parse (Parquet output) comes in Phase 1. Use --sample for now.")
        return 2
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

    p = add("parse", "split headers + learn Drain3 templates", cmd_parse)
    p.add_argument("--sample", action="store_true", help=f"only the first {config.SAMPLE_LINES:,} lines")
    p.add_argument("--top", type=int, default=10, help="how many templates to print")
    add("profile", "dataset profile (profile.json)", not_yet("Phase 1"))
    add("detect", "run anomaly detectors", not_yet("Phase 2"))
    add("evaluate", "precision/recall/F1/MCC or injected-anomaly rate", not_yet("Phase 2"))
    add("analyse", "run the agents end to end", not_yet("Phase 2"))

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
