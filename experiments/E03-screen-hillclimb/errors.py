"""E03-screen-hillclimb error reading (logic in `villagedrift.screen.errors`).

uv run python experiments/E03-screen-hillclimb/errors.py <config> [--compare <config> ...]
"""

from pathlib import Path

from villagedrift.screen.errors import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parent, seed="e03-errors")
