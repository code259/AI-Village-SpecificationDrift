import argparse
import logging
from pathlib import Path

from villagedrift.ingest import ingest


def main() -> None:
    p = argparse.ArgumentParser(prog="villagedrift")
    sub = p.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="raw jsonl.gz -> derived Parquet")
    ing.add_argument("--village", required=True)
    ing.add_argument("--tables", help="comma-separated subset (default: all)")
    ing.add_argument("--allow-partial", action="store_true", help="tolerate a truncated gzip")
    ing.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.cmd == "ingest":
        tables = [t.strip() for t in args.tables.split(",")] if args.tables else None
        ingest(args.village, args.root, tables, args.allow_partial)


if __name__ == "__main__":
    main()
