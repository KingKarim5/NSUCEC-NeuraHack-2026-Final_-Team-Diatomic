# Live demo script (about 8 minutes)

Start: `docker compose up --build` (or `run.ps1`), then open http://localhost:8000. Set *Acting as* to a
coordinator name. If anything was clicked before the demo, use **Ingest & Scenarios → Reset to baseline**.

## 0. Baseline (1 min): detect → explain → prioritize
1. Queue: **#1 DMA-GUL-014**, priority about 77, confidence 0.84. Point at the T/H/R/I factor bars.
2. Click it. Show the patterns *Night-flow uplift + Apparent loss widening + Pressure drop + Aging leak
   WO + Citizen report cluster*, the night-flow chart (hollow = labelled synthetic history), +18% vs the
   28-day baseline, the CUSUM alarm, the NRW band, clinic 112 m / school 173 m, and WO-8831 open 13 days.
3. Show the Bangla alert, the priority card and the fusion policy trace (P5 corroboration).
4. **Ownership:** CASE-0001, linked WO-8831. Pick CREW-N1 and press *Assign*. Owner = your name,
   sent to = CREW-N1, next step = acoustic survey before excavation, status *assigned*. The audit row
   appears. Switch to *Crew lead* and press *Acknowledge*.
5. Point out that #2 MDP-007 is already a multi-cause case (demand surge plus leak) with confidence
   0.55, so it needs review.

## Scenario B: report flood with flat metrics (judge may pick this)
1. Ingest & Scenarios → **Apply B**. The rank-change table appears.
2. Queue: **DMA-DHN-003** rises to #3 with priority about 29, **confidence 0.55**, ⚑ review, badge
   *verification-first*. It does **not** outrank the real leak.
3. Detail:
   * *Report clusters after dedup*: **10 reports → 3 independent** clusters (one social thread of 8,
     one app report, one call-centre report). Each member shows why it was merged: explicit
     `duplicate_of`, text similarity, or social repost. RPT-B-0005 / 0007 / 0009 had no DMA hint and
     were located through the gazetteer.
   * *Where signals disagree*: `reports_vs_scada`. Night flow −1%, pressure flat.
   * Fusion trace: **P1** → hydraulic confidence ×0.5, cap 0.55.
   * Next step: *verify first (call back reporters + spot pressure reading)*. Crew: *waiting - no
     matching crew on shift (crew limit)*, because the single night crew is already suggested for the
     two real leaks.
   * Alternatives: local supply interruption, viral posts. RPT-B-0006 "জলাবদ্ধতা না পানি নেই" is read correctly as *not waterlogging, no water* (negation shown on the report).
   * Bangla alert: "...মিটার ও চাপের তথ্য স্বাভাবিক, তাই এটি যাচাই না করে নিশ্চিত বলা যাচ্ছে না... আস্থা মাঝারি".
4. Try *Assign* without ticking "I reviewed the evidence". It is **blocked (409)**. Tick it and assign:
   a human made the decision.

## Scenario C: stale and offline pressure (judge may pick this)
1. **Apply C**. A purple banner names the degraded DMAs, and the ingest pill shows *degraded*.
2. **GUL-014**: badge *DEGRADED*, confidence **0.50** (was 0.84). Shows "Pressure inputs frozen at
   2025-12-01T14:32:00Z (feed stale)" and the caveat "metrics flagged estimated|stale at 18:00Z; using
   last known readings observed 2025-12-01T00:00Z". Next step changes to *verify on site, do not rely
   on the rank alone*.
3. **MDP-007**: feed *offline*, confidence **0.32** (cap 0.40), never shown as high.
4. **DHN-003**: feed *live*, so it is unaffected. This is per-DMA degraded mode, not a global switch.
5. `/ready` shows `"ingest": "degraded"` with the list of degraded DMAs.
6. The Bangla alert includes "সেন্সরের তথ্য হালনাগাদ হচ্ছে না; শেষ তথ্য ২০৮ মিনিট আগের".

## B + C together (tie-break)
*Replay B + C together* (or `python -m app.cli scenario BC`). DHN stays verification-first, while GUL
and MDP are degraded. Both behaviours hold on the same baseline.

## Scenario D: heat demand + leak (if asked)
**Apply D**. MDP-007 shows *Demand surge* **and** *Night-flow uplift / Apparent loss widening*; the
narrative names both causes and the leak is not suppressed. The clock moves to 2025-12-03, so the other
DMAs have had no reading for 48 h: an amber *late data* banner and a `late 48h` badge appear, and their
confidence is capped at 0.60 (rule **P8**). The platform admits it is working from old readings.

## Resilience (1 min)
System & Resilience tab:
* **Break `reports`**: amber banner, `missing_roles`, confidence capped at 0.65, ranking continues on
  three roles. Press *Recover*.
* **Break `fusion`**: red banner, FALLBACK rule ranker, every item flagged for review. Press *Recover*.
* **Break `db`**: cached read-only snapshot; case buttons are disabled and return 503. Press *Recover*.
* Show `/metrics` (role_up, rejections, latency) and the event log.

## Scenario E: closure (if there is time)
**Apply E**. WO-8831 is closed (`leak_repaired`) with its owner preserved. CASE-0001 moves to *closed*
by `close_via_work_order` in the audit. GUL drops out of #1 and is not auto-reopened on residual
signals. Cases & Audit → *export full audit (CSV)*.

## Load test evidence
`docs/LOADTEST.md`: `/api/queue` at 25 concurrent users, p95 36 ms, 0 errors. Re-run live with
`python scripts/loadtest.py --path /api/queue --concurrency 25 --requests 2000`.
