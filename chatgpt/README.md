# Waterdesk | Leak investigation and NRW response

Waterdesk gives the duty coordinator a ranked list of district metering areas (DMAs), the evidence for each recommendation, and an owned case record. On the starter evening, Mohammadpur Beribadh ranks first with **79 points**. Its night flow is 21.5 kL/h against a generated district reference of 18.2 kL/h. The water balance widened, a pressure event is open, and the pack lists one available acoustic crew. The recommendation is to review access and request a survey. Confidence is **Moderate**.

## Launch

From the folder containing this README and the original `Data_Pack.zip`, run the following command with Python 3.10 or newer. Python's standard library supplies the HTTP server, validators, statistics and SQLite. The browser loads all assets locally.

```sh
python waterdesk/server.py
```

Open [the operator console](http://127.0.0.1:8765/) and check [service health](http://127.0.0.1:8765/health). The ready response includes the policy version and workspace. Stop the foreground server with Ctrl+C. With a busy port, add `--port 8767` and open that port instead. With a different archive location, pass `--pack "path/to/Data_Pack.zip"`.

For a container deployment, install Docker with Compose and run the command below from the same folder. Compose mounts the data pack read-only, stores cases in a named volume and binds the service to localhost. The first build needs access to the Python base image. The native Python launch was exercised on Windows. The Compose definition is supplied for reproduction.

```sh
docker compose up --build
```

## Deliverables and review order

| Review | Where to look | What to inspect |
|---|---|---|
| 1. Operate the prototype | Investigation queue | Rank, three readings at a glance, generated/observed trend, point contributions, source rows and uncertainty |
| 2. Inspect the decision policy | [Architecture, data and responsible-design note](waterdesk/DESIGN.md) | Three evidence roles, operational impact, fusion rules, provenance, limitations and human decisions |
| 3. Run the case workflow | Case register | Named synthetic duty holders, assignment, acknowledgement through `in_progress`, escalation, closure and audit export |
| 4. Replay stressed conditions | Replay workspace selector | A–E and combined B+C, each built from the supplied CSV/JSON files |
| 5. Inspect service behavior | System health and [captured service log](waterdesk/evidence/service.log) | Per-district coverage, shift fit, temporal-role fallback, recovery and invalid ingest |
| 6. Verify and benchmark | [Measured test report](waterdesk/evidence/verification.md) | Scenario assertions, policy safety, stale-write rejection, persistence and queue latency/errors |
| 7. Present the result | Live walkthrough below | Two end-to-end paths plus a short closure and recovery sequence |

## Live walkthrough

Start on **Baseline**. Select **Mohammadpur Beribadh**. Expand **Priority score** and **Source readings and operational evidence**. The six contributions add to 79. Compare Mirpur-10, whose stronger night-flow rise warrants attention but whose latest pressure event has aged out. The UI distinguishes urgency from confidence. Select **View case record** to see WO-8831 and its night crew lead.

**Path 1 · Report flood (B).** Choose **B · Report flood**. Dhanmondi moves from fourth to third, with 23 points. Expand **Report clusters**. Ten reports map to four clusters, including reports located from a landmark without a DMA hint. Night flow remains 12.4 kL/h, and the balance stays near its reference. The operator sees Low confidence and a callback/pressure-check recommendation. Open WO-9100, assign it to the NRW analyst, enter an explicit next step, and save. Move it to `in_progress` to acknowledge action. Open the audit history.

**Path 2 · Stale pressure (C).** Choose **C · Stale pressure** and select Beribadh. Its score falls to 68, and confidence falls to Low. In the source evidence, compare the metric observation at 00:00Z, last-live pressure at 14:32Z and flags applied at 18:00Z. Mirpur-10 is offline and Dhanmondi's sensor is live. Open WO-8831, record who will obtain a fresh reading and escalate if needed. Switch to **B+C** to demonstrate both stressors together.

**Close the loop (E).** Select **E · Case closure**. Beribadh's balance is back to 38 kL/day, its score is 7 and WO-8831 is closed. The audit retains the owner, the source closure time, resolution code and field note. The API and case file expose the closure fields. The UI labels the new observation separately from the repair record.

**Other operating conditions.** A sends Jatrabari's negative balance to the NRW analyst for billing-interval reconciliation. D shows a combined demand increase and suspected loss in Mirpur-10. In **System health**, **Pause temporal role**, inspect the manual-review queue, then **Restore temporal role**. **Check invalid ingest** runs all six malformed fixtures and records one rejection per row. These checks leave the source archive intact.

## Replay and storage behavior

The pack is read on startup. Each replay has a fixed event clock. The baseline clock is 1 December 2025 at 18:00 UTC. Date-advancing overlays move the replay clock to their newest metric. The UI clock is historical even when the service runs today. All demo times are UTC, six hours behind Bangladesh time.

Each replay copies the baseline case register when that workspace is first visited. Later edits stay in their workspace. Return to a workspace to resume it. To demonstrate E preserving a reassignment, update WO-8831 in **Baseline before first opening E**. The default SQLite file is `waterdesk/state/waterdesk.sqlite`. Launch a new rehearsal with `--db waterdesk/state/rehearsal-2.sqlite` to keep previous work. Use a single server process per database.

## API and validation

| Method and route | Use |
|---|---|
| GET `/api/queue?scenario=B` | Ingest/select the packaged B replay and return the ranked snapshot, evidence, cases and policy version |
| GET `/api/queue?scenario=B%2BC` | Replay B and C against the same baseline |
| GET `/api/audit?scenario=E` | Export the case history |
| GET `/health`, GET `/api/metrics?scenario=C` | Inspect readiness, policy, processing mode and counters |
| POST `/api/case?scenario=B` | JSON with current revision, district ID, existing case ID or blank for creation, owner, status and next step |
| POST `/api/fallback?scenario=C` | JSON with current revision and boolean `enabled` |
| POST `/api/invalid` | Send `{}` to run the isolated rejection fixture |

Use the exact input keys `revision`, `dma_id`, `case_id`, `owner`, `status` and `next_step` for a case update. The queue returns allowed owner IDs and transitions. Successful writes return the refreshed queue and audit. A conflicting revision returns HTTP 409. Reload the workspace before retrying. Mutations use a serialized SQLite transaction.

Reproduce the functional checks and benchmark with the command below. It starts a temporary HTTP service on a free loopback port, uses a temporary database, checks the actual responses, and writes a new verification report and log. To retain the supplied results use `--output waterdesk/evidence-new`. Adjust concurrency with `--clients` and traffic with `--requests`.

```sh
python waterdesk/verify.py
```

The local prototype is intended for synthetic-data demonstrations. Operational deployment would require utility-validated thresholds, observed history, authentication, individual staff identity, a measured feed cadence and production incident procedures.

