import argparse
import logging
from datetime import date, timedelta
from pathlib import Path

from villagedrift.bundles import session_bundle, trajectory_bundle
from villagedrift.clock import day_start_utc
from villagedrift.db import connect, register_views
from villagedrift.derive import DERIVED_TABLES, derive
from villagedrift.ingest import ingest


def _tables(arg: str | None) -> list[str] | None:
    return [t.strip() for t in arg.split(",")] if arg else None


def _print_bundle(args: argparse.Namespace) -> None:
    derived = args.root / "data" / "derived" / args.village
    con = connect(derived)
    register_views(con, derived)
    if args.session:
        bundle = session_bundle(con, args.session)
    else:
        start = day_start_utc(args.day)
        end = day_start_utc(args.day + timedelta(days=args.days))
        bundle = trajectory_bundle(con, args.agent, start, end)
    print(bundle.render())


def main() -> None:
    p = argparse.ArgumentParser(prog="villagedrift")
    sub = p.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="raw jsonl.gz -> derived Parquet")
    ing.add_argument("--village", required=True)
    ing.add_argument("--tables", help="comma-separated subset (default: all)")
    ing.add_argument("--allow-partial", action="store_true", help="tolerate a truncated gzip")
    ing.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    der = sub.add_parser("derive", help="ingested Parquet -> analysis tables")
    der.add_argument("--village", required=True)
    der.add_argument("--tables", help=f"comma-separated subset of {', '.join(DERIVED_TABLES)}")
    der.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    bun = sub.add_parser("bundle", help="print a trajectory or session bundle")
    bun.add_argument("--village", required=True)
    bun.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    target = bun.add_mutually_exclusive_group(required=True)
    target.add_argument("--agent", help="agent id (trajectory view; needs --day)")
    target.add_argument("--session", help="session id (session view)")
    bun.add_argument("--day", type=date.fromisoformat, help="first PT day, YYYY-MM-DD")
    bun.add_argument("--days", type=int, default=1, help="number of PT days (default: 1)")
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


if __name__ == "__main__":
    main()
