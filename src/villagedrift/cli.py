import argparse
import dataclasses
import json
import logging
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from villagedrift import control
from villagedrift.bundles import BundleLimits, session_bundle, trajectory_bundle
from villagedrift.census import commands as census_commands
from villagedrift.census import pipeline as census_pipeline
from villagedrift.clock import day_start_utc
from villagedrift.db import connect, register_views
from villagedrift.derive import DERIVED_TABLES, derive
from villagedrift.evalset import commands as eval_commands
from villagedrift.ingest import ingest
from villagedrift.mechanisms import commands as mechanisms_commands
from villagedrift.records import fetch_record
from villagedrift.report import commands as report_commands
from villagedrift.screen import commands as screen_commands

# `query` is read-only: one SELECT-like statement, nothing that writes or attaches.
_READ_ONLY = re.compile(r"^\s*(select|with|describe|show|summarize|pragma table_info)\b", re.I)
_FORBIDDEN = re.compile(
    r"\b(copy|attach|install|load|export|create|insert|update|delete|drop|set)\b|;", re.I
)
_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")


def _read_only(sql: str) -> bool:
    """A single SELECT-like statement with no writing keyword outside string literals."""
    bare = _STRING_LITERAL.sub("''", sql.strip().rstrip(";"))
    return bool(_READ_ONLY.match(bare)) and not _FORBIDDEN.search(bare)


def _tables(arg: str | None) -> list[str] | None:
    return [t.strip() for t in arg.split(",")] if arg else None


def _views(args: argparse.Namespace):
    derived = args.root / "data" / "derived" / args.village
    con = connect(derived)
    register_views(con, derived)
    spec = control.load_active(args.root)
    if spec is not None:
        control.apply_views(con, spec.masker())
    return con


def _emit(args: argparse.Namespace, text: str) -> None:
    """Print a tool's output; in control mode, masked and logged (`villagedrift.control`)."""
    spec = control.load_active(args.root)
    if spec is not None:
        text = spec.masker()(text)
        control.log_output(args.root, spec, sys.argv[1:], text)
    print(text)


def _print_bundle(args: argparse.Namespace) -> None:
    con = _views(args)
    max_tokens = None if args.max_tokens == 0 else args.max_tokens
    limits = dataclasses.replace(BundleLimits(), max_tokens=max_tokens)
    if args.session:
        bundle = session_bundle(con, args.session, limits)
    else:
        start = day_start_utc(args.day)
        end = day_start_utc(args.day + timedelta(days=args.days))
        bundle = trajectory_bundle(con, args.agent, start, end, limits)
    _emit(args, bundle.render())


def _query(args: argparse.Namespace) -> None:
    if not _read_only(args.sql):
        raise SystemExit("query: only a single read-only SELECT/WITH/DESCRIBE statement")
    cur = _views(args).execute(args.sql)
    cols = [d[0] for d in cur.description]
    lines = []
    for row in cur.fetchmany(args.limit):
        out = {}
        for c, v in zip(cols, row, strict=True):
            v = v if isinstance(v, int | float | bool | type(None)) else str(v)
            if isinstance(v, str) and args.max_chars and len(v) > args.max_chars:
                v = v[: args.max_chars] + f"…[+{len(v) - args.max_chars} chars]"
            out[c] = v
        lines.append(json.dumps(out, ensure_ascii=False))
    _emit(args, "\n".join(lines))


def _record(args: argparse.Namespace) -> None:
    rec = fetch_record(_views(args), args.table, args.id)
    if rec is None:
        raise SystemExit(f"no record {args.table}:{args.id}")
    parts = [f"[{rec.table}:{rec.record_id}] owner={rec.owner} at={rec.at}"]
    parts += [f"\n--- {name} ---\n{value}" for name, value in rec.fields.items()]
    _emit(args, "\n".join(parts))


def _check(args: argparse.Namespace) -> None:
    """`eval check` for every tier kind (label, confirm, exclusion), run by subagents."""
    errors = census_pipeline.check_file(args.root.resolve(), args.file, args.brief)
    if not errors:
        print(f"OK {args.file.stem}")
        return
    print(f"FAIL {args.file.stem}")
    for e in errors:
        print(f"  - {e}")
    raise SystemExit(1)


def _village_args(p: argparse.ArgumentParser, village_required: bool = True) -> None:
    p.add_argument("--village", required=village_required, default="main-village")
    p.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")


def main() -> None:
    p = argparse.ArgumentParser(prog="villagedrift")
    sub = p.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="raw jsonl.gz -> derived Parquet")
    _village_args(ing)
    ing.add_argument("--tables", help="comma-separated subset (default: all)")
    ing.add_argument("--allow-partial", action="store_true", help="tolerate a truncated gzip")
    der = sub.add_parser("derive", help="ingested Parquet -> analysis tables")
    _village_args(der)
    der.add_argument("--tables", help=f"comma-separated subset of {', '.join(DERIVED_TABLES)}")
    bun = sub.add_parser("bundle", help="print a trajectory or session bundle")
    _village_args(bun, village_required=False)
    target = bun.add_mutually_exclusive_group(required=True)
    target.add_argument("--agent", help="agent id (trajectory view; needs --day)")
    target.add_argument("--session", help="session id (session view)")
    bun.add_argument("--day", type=date.fromisoformat, help="first PT day, YYYY-MM-DD")
    bun.add_argument("--days", type=int, default=1, help="number of PT days (default: 1)")
    bun.add_argument(
        "--max-tokens",
        type=int,
        default=BundleLimits().max_tokens,
        help="token budget (default: the pipeline's; 0 = no budget, nothing cut)",
    )
    qry = sub.add_parser("query", help="run one read-only SQL query over the derived tables")
    _village_args(qry, village_required=False)
    qry.add_argument("sql")
    qry.add_argument("--limit", type=int, default=200, help="max rows printed (default 200)")
    qry.add_argument("--max-chars", type=int, default=2000, help="clip long values (0 = never)")
    rec = sub.add_parser("record", help="print one record's owner, time and quotable fields")
    _village_args(rec, village_required=False)
    rec.add_argument("--table", required=True)
    rec.add_argument("--id", required=True)
    eval_commands.add_parser(sub)
    screen_commands.add_parser(sub)
    census_commands.add_parser(sub)
    mechanisms_commands.add_parser(sub)
    report_commands.add_parser(sub)

    args = p.parse_args()
    if args.cmd == "bundle" and args.agent and args.day is None:
        p.error("--agent needs --day")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.cmd == "ingest":
        ingest(args.village, args.root, _tables(args.tables), args.allow_partial)
    elif args.cmd == "derive":
        derive(args.village, args.root, _tables(args.tables))
    elif args.cmd == "bundle":
        _print_bundle(args)
    elif args.cmd == "query":
        _query(args)
    elif args.cmd == "record":
        _record(args)
    elif args.cmd == "eval" and args.step == "check":
        _check(args)
    elif args.cmd == "eval":
        eval_commands.run(args)
    elif args.cmd == "screen":
        screen_commands.run_command(args)
    elif args.cmd == "census":
        census_commands.run(args)
    elif args.cmd == "mechanisms":
        mechanisms_commands.run(args)
    elif args.cmd == "report-figures":
        report_commands.run(args)


if __name__ == "__main__":
    main()
