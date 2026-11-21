import argparse
import logging
from pathlib import Path

from villagedrift.derive import DERIVED_TABLES, derive
from villagedrift.ingest import ingest


def _tables(arg: str | None) -> list[str] | None:
    return [t.strip() for t in arg.split(",")] if arg else None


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
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.cmd == "ingest":
        ingest(args.village, args.root, _tables(args.tables), args.allow_partial)
    elif args.cmd == "derive":
        derive(args.village, args.root, _tables(args.tables))


if __name__ == "__main__":
    main()
