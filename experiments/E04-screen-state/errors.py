"""E04-screen-state error reading (logic in `villagedrift.screen.errors`).

uv run python experiments/E04-screen-state/errors.py <config> [--compare <config> ...]
"""

from pathlib import Path

from villagedrift.screen.errors import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parent, seed="e04-errors")
