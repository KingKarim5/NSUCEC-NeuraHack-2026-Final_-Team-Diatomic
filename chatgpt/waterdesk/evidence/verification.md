# Verification record

Measured 2026-12-04T04:35:34+00:00 on Windows 11, AMD64, Python 3.13.3.

## Functional and resilience checks

- PASS · Eight districts have 28 labelled generated reference days each.
- PASS · All 17 supplied metric observations are retained; evaluation labels are excluded from inference.
- PASS · Rank totals reconcile to visible factors and source rows; Beribadh leads the baseline.
- PASS · Every imported case has a status and accountable owner.
- PASS · Baseline physical suspicion has a matching on-shift acoustic crew and a synthetic-reference confidence cap.
- PASS · B maps reports without hints, groups 10 posts into 4 clusters and flags flat-meter conflict.
- PASS · C preserves original observations and separate sensor, observation and flag times with per-DMA degradation.
- PASS · Combined B+C retains both inputs on the same baseline.
- PASS · A routes the −150 kL/day negative balance to interval reconciliation.
- PASS · D distinguishes rising metered demand alongside excess night flow and balance.
- PASS · All six supplied invalid rows are rejected separately and counted.
- PASS · Missing inflow suppresses confidence even with corroborating reports and pressure.
- PASS · Advancing the replay clock without new readings degrades every district.
- PASS · Optional holdout detects the Johnson Road night-flow jump and leaves Uttara at routine monitoring.
- PASS · Pausing the temporal role retains a ranked, review-only queue.
- PASS · Restoring the role preserves independent degradation from stale pressure.
- PASS · A stale concurrent edit returns HTTP 409 and adds no audit entry.
- PASS · A blank owner is rejected.
- PASS · E merges closure into the owned case, audits resolution and notes, and reranks on the new observation.
- PASS · Cases and audit survive a service restart without duplicate closure events.
- PASS · An existing replay workspace is isolated from later baseline edits.
- PASS · A human can create, assign, acknowledge and close a new case.
- PASS · All concurrent requests returned the complete eight-district queue.

## API load test

240 requests, 8 parallel clients. Each client opened a fresh loopback HTTP connection and decoded and checked the full B+C queue. The server reused its already-computed scenario snapshot. Latency includes response transfer and JSON parsing.

| Measure | Result |
|---|---:|
| path | GET /api/queue?scenario=B%2BC |
| requests | 240 |
| clients | 8 |
| errors | 0 |
| elapsed s | 0.561 |
| requests per second | 428.2 |
| median ms | 18.17 |
| p95 ms | 22.11 |
| max ms | 28.89 |

Throughput is specific to this machine and this read path. Mutation, cold recomputation, remote network latency and production traffic were outside this measurement.

## Observability

Service counters after the run.

```json
{
  "service": "ready",
  "policy": "wd-1.0",
  "scenario": "B+C",
  "counters": {
    "requests": 262,
    "fusion_runs": 16,
    "ingest_rejections": 6,
    "bad_requests": 1
  },
  "mode": "degraded",
  "revision": 0
}
```

Structured ingest, fusion, case, fallback and rejection records are in `service.log`. Test mutations used a temporary SQLite database.
