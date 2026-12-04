"""Synthetic baseline history generator (documented in docs/DATA_NOTE.md).

For each DMA, generate HISTORY_DAYS of daily rows *before* its first real observation,
anchored on that first real row. Generated rows are labelled source='synthetic_history_v1',
is_generated=1, and never overwrite pack rows.

Model per day d:
  consumption = anchor_cons * weekly(d) * (1 + N(0, 1.2%))
  apparent_loss = anchor_loss * (1 + N(0, 6%))           (anchor_loss = inflow - consumption, > 0)
  inflow = consumption + apparent_loss
  night_flow = anchor_nf * (1 + N(0, 2%)), capped below inflow/24
weekly(d): Friday/Saturday (Bangladesh weekend) -3% consumption.

Generalisation rules (a different data pack may differ from the starter one):
  * a DMA with >= 31 clean real days already fills the baseline window -> no synthetic rows;
  * a DMA whose feed has no inflow_kl gets night-flow / consumption history only (inflow NULL);
  * a DMA with no clean reading at all gets nothing (the temporal role reports 'no baseline').
"""
import zlib
from datetime import timedelta

import numpy as np

from . import config
from .util import iso, now_iso, parse_ts

SOURCE = "synthetic_history_v1"
REAL_HISTORY_ENOUGH = 31   # clean real days that already fill the temporal baseline window


def generate(db, days=None, seed=None):
    days = days or config.HISTORY_DAYS
    seed = config.HISTORY_SEED if seed is None else seed
    rows_out = []
    for d in db.query("SELECT dma_id FROM dma ORDER BY dma_id"):
        dma = d["dma_id"]
        real = db.query("SELECT * FROM metrics WHERE dma_id=? AND is_generated=0 ORDER BY ts", (dma,))
        # anchor = first clean reading; prefer one with inflow, but a DMA whose feed has no inflow
        # still gets a night-flow / consumption baseline (inflow stays NULL - never invented)
        anchor = next((r for r in real if r["flags"] == "ok" and r["inflow_kl"] is not None), None) or \
            next((r for r in real if r["flags"] == "ok"), None)
        if anchor is None:
            continue
        # a DMA whose real history already covers a full baseline window (28 d + 3 d guard) gets no
        # synthetic rows: real data always wins over generated data
        if len({r["ts"][:10] for r in real if r["flags"] == "ok"}) >= REAL_HISTORY_ENOUGH:
            continue
        first = parse_ts(real[0]["ts"])
        rng = np.random.default_rng(seed + zlib.crc32(dma.encode()))
        a_cons = anchor["metered_consumption_kl"]
        has_inflow = anchor["inflow_kl"] is not None
        a_loss = max(anchor["inflow_kl"] - a_cons, 0.02 * anchor["inflow_kl"]) if has_inflow else None
        a_nf = anchor["night_flow_kl_h"]
        for k in range(days, 0, -1):
            day = first - timedelta(days=k)
            weekly = 0.97 if day.weekday() in (4, 5) else 1.0
            # draw order (consumption, loss, night flow) is fixed so a seed always gives the same rows
            cons = a_cons * weekly * (1 + rng.normal(0, 0.012))
            loss_noise = rng.normal(0, 0.06)
            nf = a_nf * (1 + rng.normal(0, 0.02))
            inflow = None
            if has_inflow:
                inflow = cons + a_loss * (1 + loss_noise)
                nf = min(nf, inflow / 24 * 0.95)
            rows_out.append((dma, iso(day), round(cons, 1), round(nf, 2),
                             None if inflow is None else round(inflow, 1), "ok", None, SOURCE, 1, now_iso()))
    db.executemany("INSERT OR IGNORE INTO metrics(dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,"
                   "flags,ground_truth_tag,source,is_generated,ingested_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   rows_out)
    return len(rows_out)
