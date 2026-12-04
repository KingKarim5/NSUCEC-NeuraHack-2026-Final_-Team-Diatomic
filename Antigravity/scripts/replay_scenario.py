"""CLI for resetting baseline and replaying Data_Pack Scenarios A-E or invalid_ingest."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.services.scenarios import SUPPORTED_ACTIONS, replay_scenario


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reset baseline or replay Data_Pack Scenarios A-E / invalid_ingest."
    )
    parser.add_argument(
        "action",
        choices=list(SUPPORTED_ACTIONS),
        help="Action to execute: reset, a, b, c, d, e, or invalid_ingest.",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional override path for SQLite database.",
    )
    parser.add_argument(
        "--reset-first",
        action="store_true",
        help="Reset DB to baseline before applying the scenario.",
    )
    args = parser.parse_args()

    result = replay_scenario(
        args.action,
        db_path=args.db_path,
        reset_first=args.reset_first,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
