"""Deterministic 28-day baseline history generator for Data_Pack/samples/dma_metrics.csv.

Extends each DMA backwards so every DMA has at least 28 full daily baseline rows
prior to the earliest sample window (2025-11-28), giving temporal anomaly detection
(rolling median/MAD, z-score, EWMA) a real, aligned multi-week history.

Guarantees:
- Never modifies Data_Pack/samples/dma_metrics.csv in place.
- Preserves all 17 original rows verbatim (values, timestamps, flags, tags) with
  `is_synthetic_extension=false`.
- Marks every generated baseline row with `is_synthetic_extension=true`.
- Never reads or depends on `ground_truth_tag` when selecting baseline anchors.
- Enforces physical & Data_Pack invariants on every generated row:
  * non-negative metrics
  * steady positive apparent loss (`inflow_kl - metered_consumption_kl`)
  * `night_flow_kl_h < inflow_kl / 24.0`
- 100% deterministic across platforms and runs via SHA-256 seeded PRNG.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT_DIR / "Data_Pack" / "samples" / "dma_metrics.csv"
DEFAULT_OUTPUT = ROOT_DIR / "backend" / "data" / "dma_metrics_extended.csv"
DEFAULT_SEED = 20260412
DEFAULT_BASELINE_DAYS = 28

OUTPUT_COLUMNS = [
    "dma_id",
    "ts",
    "metered_consumption_kl",
    "night_flow_kl_h",
    "inflow_kl",
    "data_quality_flags",
    "ground_truth_tag",
    "is_synthetic_extension",
]


def parse_utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def dma_rng(base_seed: int, dma_id: str) -> random.Random:
    digest = hashlib.sha256(f"{base_seed}:{dma_id}".encode("utf-8")).digest()
    seed_int = int.from_bytes(digest[:8], "big")
    return random.Random(seed_int)


def select_baseline_anchor(rows: list[dict[str, str]]) -> dict[str, str]:
    """Select the earliest clean row for a DMA without inspecting ground_truth_tag."""
    ordered = sorted(rows, key=lambda r: parse_utc(r["ts"]))
    for row in ordered:
        flags = {f.strip() for f in row["data_quality_flags"].split("|") if f.strip()}
        metered = float(row["metered_consumption_kl"])
        inflow = float(row["inflow_kl"])
        if flags == {"ok"} and inflow >= metered:
            return row
    return ordered[0]


def day_of_week_factor(dma_id: str, dt: datetime) -> float:
    """Mild weekly seasonality (Fri=4, Sat=5 are Dhaka weekend days)."""
    is_weekend = dt.weekday() in (4, 5)
    # Commercial DMA (Motijheel) dips slightly on weekends; residential rises slightly.
    if dma_id == "DMA-MOT-012":
        return 0.94 if is_weekend else 1.01
    return 1.02 if is_weekend else 0.995


def extend_history(
    input_path: Path,
    output_path: Path,
    baseline_days: int = DEFAULT_BASELINE_DAYS,
    seed: int = DEFAULT_SEED,
) -> dict[str, int]:
    if not input_path.exists():
        raise FileNotFoundError(f"Input metrics CSV not found: {input_path}")

    with input_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        original_rows = list(reader)

    if not original_rows:
        raise ValueError(f"Input CSV is empty: {input_path}")

    by_dma: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in original_rows:
        by_dma[row["dma_id"]].append(row)

    # Align all DMAs to start `baseline_days` before the earliest date in the dataset
    # so every DMA has a full 28-day clean history before the Nov 28 - Dec 1 window.
    global_earliest = min(parse_utc(r["ts"]) for r in original_rows)
    start_dt = global_earliest - timedelta(days=baseline_days)

    combined_rows: list[dict[str, str]] = []
    synthetic_count = 0
    original_count = 0

    for dma_id in sorted(by_dma.keys()):
        dma_originals = sorted(by_dma[dma_id], key=lambda r: parse_utc(r["ts"]))
        existing_ts = {r["ts"] for r in dma_originals}
        anchor = select_baseline_anchor(dma_originals)

        anchor_metered = float(anchor["metered_consumption_kl"])
        anchor_night = float(anchor["night_flow_kl_h"])
        anchor_inflow = float(anchor["inflow_kl"])
        anchor_loss = max(anchor_inflow - anchor_metered, 1.0)

        rng = dma_rng(seed, dma_id)
        earliest_dma_dt = parse_utc(dma_originals[0]["ts"])

        # Generate daily baseline rows from start_dt up to earliest_dma_dt - 1 day
        cursor = start_dt
        while cursor < earliest_dma_dt:
            ts_str = format_utc(cursor)
            if ts_str not in existing_ts:
                dow = day_of_week_factor(dma_id, cursor)
                # Subtle AR-like bounded jitter around anchor
                metered = max(1.0, anchor_metered * dow * (1.0 + rng.gauss(0.0, 0.012)))
                loss = max(0.5, anchor_loss * (1.0 + rng.gauss(0.0, 0.04)))
                inflow = metered + loss

                # Keep night_flow close to anchor and strictly below inflow / 24
                night_raw = max(0.5, anchor_night * (1.0 + rng.gauss(0.0, 0.022)))
                max_night = (inflow / 24.0) - 0.1
                night_flow = min(night_raw, max_night)

                combined_rows.append(
                    {
                        "dma_id": dma_id,
                        "ts": ts_str,
                        "metered_consumption_kl": f"{metered:.1f}",
                        "night_flow_kl_h": f"{night_flow:.2f}",
                        "inflow_kl": f"{inflow:.1f}",
                        "data_quality_flags": "ok",
                        "ground_truth_tag": "",
                        "is_synthetic_extension": "true",
                    }
                )
                synthetic_count += 1
            cursor += timedelta(days=1)

        # Append untouched original rows verbatim
        for orig in dma_originals:
            combined_rows.append(
                {
                    "dma_id": orig["dma_id"],
                    "ts": orig["ts"],
                    "metered_consumption_kl": orig["metered_consumption_kl"],
                    "night_flow_kl_h": orig["night_flow_kl_h"],
                    "inflow_kl": orig["inflow_kl"],
                    "data_quality_flags": orig["data_quality_flags"],
                    "ground_truth_tag": orig.get("ground_truth_tag", ""),
                    "is_synthetic_extension": "false",
                }
            )
            original_count += 1

    # Sort deterministically by (dma_id, ts)
    combined_rows.sort(key=lambda r: (r["dma_id"], parse_utc(r["ts"])))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        writer.writerows(combined_rows)

    return {
        "dmas": len(by_dma),
        "original_rows": original_count,
        "synthetic_rows": synthetic_count,
        "total_rows": len(combined_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Deterministically extend Data_Pack/samples/dma_metrics.csv with a 28-day baseline per DMA."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Source dma_metrics.csv path.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output extended CSV path.")
    parser.add_argument("--days", type=int, default=DEFAULT_BASELINE_DAYS, help="Pre-window baseline days (default: 28).")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Deterministic PRNG seed.")
    args = parser.parse_args()

    stats = extend_history(
        input_path=args.input,
        output_path=args.output,
        baseline_days=args.days,
        seed=args.seed,
    )
    print(
        f"Wrote {stats['total_rows']} rows across {stats['dmas']} DMAs to {args.output} "
        f"(original={stats['original_rows']}, synthetic={stats['synthetic_rows']})."
    )


if __name__ == "__main__":
    main()
