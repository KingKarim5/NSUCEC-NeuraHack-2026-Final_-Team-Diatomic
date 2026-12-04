# Waterdesk work summary

Prepared on 4 December 2026 for the Team Diatomic NeuraHack prototype.

## Outcome

Built Waterdesk, a local application that helps utility operators prioritize suspected leaks and non-revenue water (NRW) investigations. The application combines district metrics, pressure events, citizen reports, open work, critical sites and crew availability. Each district recommendation includes its evidence, ranking factors, confidence, caveats and next step. Cases have an owner, status and audit history.

The complete project was copied into this chatgpt folder, and all 21 copied files were verified against the source using file hashes. The existing project directory is named NSUCEC-NeuraHack-2026-Final_-Team-Diatomic, with the final team name in the same directory name.

## How the work was carried out

1. Read the supplied problem-statement PDF and inspected the archive, schemas, samples and scenario overlays. Identified the mandatory application, intelligence, workflow, resilience, deployment and testing deliverables.
2. Built a typed ingestion layer that reads Data_Pack.zip directly. It checks required values, numeric constraints, timestamps, enumerations and district references using the constraints present in the supplied schemas. Evidence retains source filenames and CSV row numbers.
3. Extended the short metric history with 28 generated daily observations per district. Built distinct temporal, hydraulic and citizen-report roles, then combined their outputs with operational factors in an explicit policy.
4. Implemented an HTTP backend and a browser interface with an investigation queue, case register and system-health view. Added durable SQLite storage and revision checks for case edits.
5. Implemented all five supplied scenarios and combined B+C. Added the invalid-ingest fixture and a switch for pausing and restoring the temporal role.
6. Ran automated functional and resilience checks, measured concurrent API reads, inspected the browser interface and rehearsed B and C. Packaged the project and repeated verification from a clean extracted archive.

## Deliverables

| File or component | Purpose |
|---|---|
| README.md | Launch instructions, API routes, replay behavior and live-demo walkthrough |
| waterdesk/ingest.py | Archive loading, input normalization, validation, generated history and scenario assembly |
| waterdesk/policy.py | Evidence roles, report grouping, confidence handling and ranking |
| waterdesk/server.py | HTTP endpoints, case storage, transitions, revision checks, health and logs |
| waterdesk/web/ | HTML, CSS and JavaScript for the operator interface |
| waterdesk/DESIGN.md | Architecture diagram, scoring rules, data methodology, human-review boundaries and limitations |
| waterdesk/verify.py | Repeatable functional, resilience and load-test runner |
| waterdesk/evidence/verification.md | Measured verification results |
| waterdesk/evidence/service.log | Captured structured service events |
| compose.yaml and waterdesk/Dockerfile | Reproducible container-launch configuration |
| Waterdesk_submission.zip | Packaged source, data pack, instructions and evidence |
| waterdesk/state/ | Copied local case database and saved replay state |

The original PDF and dataset are also present in the folder. This summary was added after the submission ZIP was created and is available beside that ZIP.

## Decision logic and data assumptions

The temporal role compares each district's current night flow with its own reference median. The hydraulic role examines inflow less metered consumption, the change in that balance, and recent pressure events. The citizen-report role uses a six-hour window, district hints, landmark aliases, explicit duplicate links and text or intent similarity to group reports.

The fusion policy assigns a working interpretation and an action. An increase in night flow and excess balance supports a suspected physical-loss investigation. A negative balance or billing flag leads to interval reconciliation. A report surge with flat metrics leads to independent callbacks and a pressure check. Rising metered demand alongside flow and balance anomalies produces a combined-demand-and-loss interpretation.

The score adds six visible factors covering night flow or billing, balance or pressure, report clusters, work urgency, critical sites and crew fit. Scores express review priority. Confidence reflects the available support and data quality. All recommendations remain subject to human review.

The source contains eight districts and 17 metric observations. To demonstrate a multi-week reference, 224 observations were generated using the earliest supplied reading for each district and a deterministic weekly variation of 2.5 percent. The generated rows are labelled and visually distinguished from supplied readings. This assumes the earliest reading provides a reasonable reference scale. Confidence is capped at Moderate because the reference history is generated.

The baseline replay time is 1 December 2025 at 18:00 UTC. Later scenario observations advance that clock. Freshness is evaluated against the replay time. Daily metrics at least 36 hours old and pressure evidence older than six hours receive freshness caveats. Missing or stale evidence lowers confidence to Low. Ground-truth labels are excluded from inference.

## Case workflow and operator controls

Imported work orders retain their supplied assignment roles. Missing ownership defaults to the duty coordinator. The UI adds fictional staff display names for demonstration. Operators can create, assign, acknowledge through in_progress, escalate and close investigations while recording the next action or closure note.

SQLite persists the case register and audit history. Revision checks reject an outdated concurrent edit with HTTP 409. Each replay copies baseline cases on its first visit, then keeps its own edits. Scenario E merges its closure into the existing work order, preserves ownership and records closure time, resolution code and notes.

The application supports investigation decisions. Case updates affect the local register. Billing changes, service changes, valve operation and enforcement decisions have no application endpoints. Crew fit reflects supplied capability and shift availability; actual deployment of a crew remains a coordinator decision.

## Scenario results

| Scenario | Observed behavior |
|---|---|
| Baseline | Mohammadpur Beribadh leads with 79 points and Moderate confidence. The recommendation is to review access and request an acoustic survey. |
| A, billing spike | Jatrabari's negative balance of 150 kL/day is classified as a billing-cycle anomaly requiring reconciliation. |
| B, report flood | Ten Dhanmondi reports form four clusters. Flat metrics produce Low confidence and a verification-first recommendation. |
| C, stale pressure | Beribadh becomes stale, Mirpur-10 offline and Dhanmondi live. Original metric values and timestamps remain available alongside sensor and flag-application times. Beribadh drops to 68 points and Low confidence. |
| B+C | Report flooding and pressure degradation are applied together on the baseline. |
| D, combined stress | Mirpur-10 shows rising demand alongside suspected physical loss. Heat attribution remains unverified because temperature data is absent. |
| E, closure | WO-8831 closes with its owner and resolution details retained. A new normalized observation lowers Beribadh to 7 points. |

## Verification performed

All 23 automated checks passed. They cover schema rejection, scenario behavior, score reconciliation, missing-data confidence, timestamp ageing, optional holdout behavior, fallback and recovery, ownership, workflow transitions, stale-write rejection, persistence and workspace isolation.

The load test sent 240 requests through eight concurrent clients to the B+C queue API. Every response contained the complete eight-district queue.

| Measure | Observed result |
|---|---:|
| Errors | 0 |
| Median latency | 18.17 ms |
| 95th-percentile latency | 22.11 ms |
| Maximum latency | 28.89 ms |
| Throughput | 428.2 requests/second |

This measured a warm cached queue over local HTTP on Windows 11 with Python 3.13.3. It establishes behavior for that machine and read path. Cold recomputation, remote traffic and mutation throughput require separate measurements.

Browser checks covered the rendered queue, scenario B report conflict, scenario C timestamps and degraded confidence, and the case controls. JavaScript syntax validation passed. A clean extraction of the submission ZIP also passed all 23 checks using Python with site packages disabled, confirming the standard-library dependency choice. That smaller clean-package load run used 24 requests and three clients with zero errors.

## Running and reviewing the project

From this chatgpt folder, run the command below with Python 3.10 or newer.

```sh
python waterdesk/server.py
```

Open http://127.0.0.1:8765/ in a browser. Check http://127.0.0.1:8765/health for readiness. To use another port, append --port 8767. The earlier preview used port 8766 and was launched from the original workspace.

To rerun verification while retaining the original captured results, run the following command.

```sh
python waterdesk/verify.py --output waterdesk/evidence-new
```

For the demonstration, inspect the baseline evidence and scoring, replay B and C, update an owned case, show E's closure, and demonstrate temporal-role fallback and recovery. README.md contains the detailed walkthrough.

## Remaining limitations

The prototype uses synthetic data, generated history and manually chosen policy weights. It has behavioral validation on the supplied fixtures, while field accuracy and real-world leak detection performance remain unmeasured. Report grouping uses lightweight text and intent heuristics. Crew matching uses a snapshot and does not reserve capacity. The interface uses district and critical-site context; a geographic map was omitted because supplied polygons cover only two districts.

The native Python launch was verified. Docker Compose files were prepared but Docker deployment was not executed. Operational deployment would require authenticated individual staff accounts, utility-calibrated policy thresholds, observed historical data, known feed cadence, and production storage and incident procedures. The current storage model assumes one server process per database.