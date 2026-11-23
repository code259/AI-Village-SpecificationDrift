"""Evaluate one E03 round (logic in `villagedrift.screen.rounds`).

uv run python experiments/E03-screen-hillclimb/evaluate_round.py --round N --incumbent X \
    --candidates Y Z \
    [--pairs A:B] [--baselines] [--name final] [--watch ids.txt]
"""

from pathlib import Path

from villagedrift.screen.rounds import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parent)
