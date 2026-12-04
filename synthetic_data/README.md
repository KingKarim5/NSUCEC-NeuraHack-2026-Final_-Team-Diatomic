# Synthetic data (extended metrics history)

The starter pack has only 1-4 days of metrics per DMA, too short for a baseline. The platform extends
it with a **labelled, seeded synthetic history** (problem statement, section 12). Original pack rows are
never changed.

| File | Contents |
|---|---|
| `dma_metrics_extended.csv` | Every metrics row the platform analyses: the Data_Pack rows (`is_generated=0`, `source=samples/dma_metrics.csv`) plus the synthetic baseline (`is_generated=1`, `source=synthetic_history_v1`) |
| `synthetic_history_only.csv` | Only the generated rows |

* **Generator:** `app/history.py` (`synthetic_history_v1`), seed `HISTORY_SEED=2026`, `HISTORY_DAYS=42`.
  42 daily rows per DMA before its first real observation: 336 rows across 8 DMAs.
* **Model:** consumption = anchor × weekly pattern (Fri/Sat −3 %) × (1 + N(0, 1.2 %)); apparent loss =
  anchor loss × (1 + N(0, 6 %)); inflow = consumption + apparent loss; night flow = anchor × (1 + N(0, 2 %)),
  capped below inflow/24. Anchors are each DMA's first real row.
* **Live copy:** the running platform serves the same file at `/api/data/metrics_extended.csv`
  (e.g. https://nrw-command.vercel.app/api/data/metrics_extended.csv).
* **Regenerate:** `python -m scripts.export_synthetic`.

Assumptions and limitations are in [`docs/DATA_NOTE.md`](../docs/DATA_NOTE.md). All values are synthetic;
no real customer data is used.
