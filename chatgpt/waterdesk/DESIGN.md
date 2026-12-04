# How Waterdesk chooses an investigation

## Decision and architecture

The unit of prioritization is a district metering area. A score represents the order in which the coordinator should review districts during this replay. A confidence label describes support for the working interpretation. An urgent but poorly observed district can rank near the top while its recommended action is to collect better evidence.

```mermaid
flowchart LR
    P["Organizer ZIP · samples, schemas and scenario files"] --> I["Typed ingest · validate IDs, UTC times, ranges and flags"]
    I --> T["Temporal role · district reference and night-flow change"]
    I --> H["Hydraulic role · apparent balance and pressure events"]
    I --> R["Citizen-report role · location, deduplication and time window"]
    I --> O["Operations · sites, SLA and crew shift"]
    T --> F["Fusion · conflict policy, confidence and additive rank"]
    H --> F
    R --> F
    O --> F
    F --> Q["Queue API · evidence snapshot"]
    Q --> UI["Operator console · queue, case register and health"]
    UI --> C["Human case updates · SQLite with revision checks"]
    C --> O
    I --> M["Structured logs, health and counters"]
    F --> M
    C --> M
    M --> UI
```

`ingest.py` reads and validates the supplied archive. `policy.py` computes decision features, assigns a working pattern, then ranks districts. `server.py` serves the UI and JSON, commits case/audit changes, and refreshes the cached queue after each write. Turn on fallback to inspect the reduced-role path. All components run on one CPU process with a threaded HTTP listener.

## Data note

| Input from the pack | Coverage and interpretation |
|---|---|
| DMA master and daily metrics | Eight districts, 17 supplied metric observations. Three have four days and five have one day. Intraday overlays are point checks. |
| Pressure events | Three events across three districts. An event interval and its feed status carry distinct meanings. A closed event is historical evidence. |
| Reports and gazetteer | Five baseline reports and eight landmark records. B adds ten reports. Original text, source row, location method and cluster ID remain inspectable. |
| Work orders | Four baseline work orders. A literal `null` assignee becomes a missing value. The duty coordinator takes ownership on import. |
| Sites and crews | Five critical sites, five crews. At the baseline time only Night Acoustic Crew 1 is available. A site in a DMA contributes district-level impact. Exact distance to a suspected leak is unknown. |
| Geography | The queue uses the eight supplied district names and IDs. Only two districts have supplied polygons, so the operator uses district context and named sites. |
| Scenarios and fixtures | A–E are loaded from the organizer's overlays. Invalid examples are exercised separately. Ground-truth tags and holdout notes stay outside inference. |

**Generated reference.** For each district, take its earliest supplied metric row as a scale anchor. Generate the preceding 28 days at daily cadence. Multiply night flow, consumption and inflow by `1 + 0.025 × sin(2π × days_before_anchor / 7)` and round to three decimals. This yields 224 deterministic rows and preserves the anchor's balance relationship. Rows carry `generated=true`, source text and the `estimated` quality flag. The chart distinguishes these from supplied observations. Reference medians use only these 28 generated days and remain fixed across replays. The current reading always comes from supplied observations.

This backcast assumes the first reading is a plausible starting scale. A district already experiencing elevated flow on its first supplied day could therefore be under-ranked. The small deterministic weekly variation supplies a demonstrable reference window. It provides no independent evidence of real seasonality, calibration or leak prevalence. No water-loss volume forecast or statistical probability is inferred from it.

**Ingest contract.** CSV columns are typed using the organizer's schema properties. The loader checks the required fields, types, minima, enums, patterns, maximum lengths and timestamp formats used in these schemas. It checks referenced districts against the master. Pipe-separated metric flags become arrays. IDs, exact input filenames and CSV row numbers remain attached to evidence. Generated fields, source provenance, case owner and next step are local extensions. Flag-only overlays retain their separate application time. The original archive is read-only. Missing optional inflow is represented as an unknown balance. Invalid packaged baseline files fail startup. The invalid-row demo returns individual rejections without mutating the operational dataset.

## Intelligence roles and trade-offs

| Role | Input and technique | Effect on the recommendation |
|---|---|---|
| Temporal anomaly | Percentage change in minimum night flow against the district reference median. Calculate the separate change in metered use. | A night-flow rise of at least 10% triggers investigation. A rise with little balance evidence calls for a repeat reading. |
| Hydraulic evidence | Calculate daily apparent loss as inflow less metered volume. Compare it with that district's reference balance. Evaluate open, recent pressure events separately. | A night-flow rise plus at least 10 kL/day excess balance supports suspected physical loss. At least 15% metered-demand growth adds a possible demand component. A negative balance or billing flag routes to meter reconciliation. |
| Citizen reports | Six-hour rolling report window. Use hints or a unique normalized landmark alias. Follow available duplicate links, then compare text within a 30-minute district window. Text similarity of at least 0.82, or the same recognized intent, channel and landmark, joins a cluster. | Count clusters with a capped contribution. Reports with flat night flow and no active pressure event produce a verification-first recommendation. Ambiguous or conflicting location matches go into the unmapped list for review. |
| Operational impact | Shortest remaining SLA on open work, number of critical sites, and an available crew whose capability matches the investigation at the replay time. | Site and SLA evidence increase review urgency. A small crew-fit bonus favors feasible acoustic verification. Human assignment remains a separate case action. |

**Ranking factors.** Scores add the six displayed point contributions. Ties use ascending DMA ID. The policy is deterministic and versioned `wd-1.0`. Weights are design choices for the competition. A utility would need to tune them using verified outcomes and crew costs.

| Factor | Points |
|---|---|
| Night flow / billing | Round 1.25 × positive percentage uplift, capped at 30. Billing anomalies receive 16 analyst-review points. Pausing the temporal role gives zero. |
| Balance / pressure | Half the positive excess balance in kL/day, rounded and capped at 20, plus 7 for a fresh open pressure event. Billing anomalies suppress the balance term. Fallback retains only active-event points. |
| Report clusters | Four points per cluster, capped at 15. |
| Work urgency | For an active case with an SLA, round 14 minus positive remaining hours divided by 12, with a floor of 2. Supplied SLA hours are anchored to the baseline replay clock. Closed work contributes zero. |
| Critical sites | Four per listed site, capped at 8, when a signal or open case warrants review. |
| Crew fit | Four for a multi-signal suspected loss with matching acoustic capability, an available on-shift crew and no quality or conflict caveat. |

For baseline Beribadh the calculation is **23 + 25 + 8 + 11 + 8 + 4 = 79**. C removes the active-event and crew-fit contributions. The retained balance and night flow still justify investigating. The score changes to **68** and confidence falls to **Low**. In B, Dhanmondi gains 15 report points while its hydraulic score stays zero. Its four clusters have already reached the cap, so repeating the same complaint cannot keep escalating its score.

## Freshness, conflict and responsible design

- All freshness decisions use the explicit historical replay time. Daily metrics at least 36 hours old are overdue. Pressure evidence older than six hours is aged even if its last supplied status said live. Outside C, an event endpoint or start is only a proxy for last contact. C supplies explicit heartbeat times.
- Stale, offline, missing or aged pressure, stale/estimated/interpolated current metrics, missing metric inputs or baselines, reporting conflict, billing artifacts and temporal-role outage each lower confidence to Low. Moderate is the ceiling for this generated reference. Operators can inspect the relevant caveat and times. The priority score has units of policy points.
- Distinct report clusters may still describe a single incident. Explicit duplicates are partial, aliases can be ambiguous, and coarse multilingual intent matching can merge independent reports. Sparse reporting can also understate harm. Analysts can inspect original reports and follow up with independent callers.
- Elevated flow may reflect demand or meter/boundary error. Attribution of heat is unverified because no temperature observations are supplied. An apparent-loss balance is a screening measure, not a measured leak discharge.
- Crew availability comes from a shift snapshot. The prototype compares capability and feasibility. It does not schedule jobs, reserve crew capacity or dispatch staff. A coordinator verifies actual availability and owns each handoff. Named duty holders are fictional display labels for the pack's assignment roles.
- Case actions affect only the local investigation register. The API has no interface to change billing, interrupt service, actuate valves or deliver an enforcement verdict. The app contains no customer-level inference. E's repair note comes from the supplied work-order update.
- The demo assumes one trusted local coordinator and a single server instance. Case status, owner and next step are stored with each audit event. For operational use, authenticate each actor, authorize edits, protect field notes and establish retention. Structured service logs contain event types, synthetic IDs, counters and validation reasons. They omit report text and operator notes.

## Validation and limits

The verification runner exercises the HTTP entry points for all replays and the case lifecycle, including revision conflicts, independent workspaces, store reopening and recovery. It checks missing inflow and clock-driven ageing directly against the policy. The optional holdout contributes only its night-flow reading, timestamp and district ID. The test carries forward the latest metered volume and inflow to complete the record and labels that balance estimated. Johnson Road should trigger a night-flow anomaly and the Uttara control should remain at routine monitoring.

These are behavioral tests on synthetic fixtures. They do not estimate field accuracy, precision, recall or the cost of a missed leak. The load report measures concurrent reads of a warm queue on this machine. The snapshot is recomputed after case or role changes. See the measured report and structured log under `evidence/`.

