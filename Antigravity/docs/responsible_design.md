# Responsible Design & Operational Safety Boundaries

## 1. Human-in-the-Loop Command Boundaries

This platform is a **decision-support and prioritization tool** for utility engineers and shift supervisors — never an autonomous control system:

- **No Autonomous Valve Shutoffs:** The platform never issues SCADA commands, valve closures, or pressure-reducing actuation. Every recommended action requires explicit operator review and crew dispatch.
- **No Automated Billing Adjustments:** Billing anomalies (`billing_batch_artifact`) are flagged for metering/billing team reconciliation only; no customer bills or meter records are altered.
- **No Theft or Illegal-Use Verdicts:** In accordance with `work_orders.schema.json`, `illegal_connection_review` is strictly an administrative review category. Neither the fusion engine nor Bangla operator alerts ever claim proof of water theft or illegal connections.

## 2. Safe Wording & Certainty Guardrails

- **Grounded Bangla Alerts (`explainer.py`):** Every number in a generated Bangla alert is interpolated directly from stored database metrics (zero LLM hallucination or invented figures). Unit tests assert the absence of theft accusations (`চুরি`, `অবৈধ`, `theft`, `illegal`) and auto-shutoff instructions (`shutoff`, `বন্ধ করে দিন`).
- **Degraded Telemetry Uncertainty (Scenario C):** Whenever a sensor is `stale` or `offline` (or `data_quality_flags` includes `stale`), `degraded_mode=True` caps confidence at `low` (`<= 0.44`), surfaces `last_live_at` and `overlay_applied_at`, and forbids high-certainty dispatch wording.
- **Ambiguous Location Guard (`reports_nlp.py`):** Unqualified location mentions such as `"Mirpur"` alone (ambiguous between `DMA-MDP-007` and `DMA-MDP-019`) are flagged for operator review rather than guessed.

## 3. Privacy & Auditability

- **PII Redaction in Logs (`runtime.py`):** Structured JSON HTTP request logs pass paths and query strings through `redact_pii()`, masking email addresses and Bangladeshi/international phone numbers (`[REDACTED_EMAIL]`, `[REDACTED_PHONE]`).
- **No Hardcoded Secrets:** All configuration uses environment variables (`WATER_LOSS_DB_PATH`, `VITE_API_BASE_URL`) with safe local defaults.
- **Immutable Audit Trail (`case_audit_log`):** Every case creation, crew assignment, status transition (`open -> assigned -> acknowledged -> escalated / closed`), and Scenario E work-order update appends an immutable record with `actor`, `old_status`, `new_status`, `notes`, and UTC timestamp, exportable as JSON via `GET /api/cases/{case_id}/audit?download=true`.

## 4. Known False-Positive Patterns & Mitigations

1. **Billing Batch Spikes (Scenario A):** Sudden jump in `metered_consumption_kl` with flat `inflow_kl` and flat `night_flow_kl_h` produces negative apparent loss. Mitigated by classifying as `billing_batch_artifact` and suppressing leak dispatch.
2. **Viral / Duplicate Citizen Report Floods (Scenario B):** Rapid burst of social-media duplicates with flat DMA night flow. Mitigated by Union-Find deduplication (`duplicate_of` + text/time similarity), Bangla negation handling, capping confidence at `medium`/`low`, and routing to `report_driven_verification_first` (`review_required=True`).
3. **Heat Demand Surges (Scenario D):** Metered consumption and inflow rise together. Mitigated by separating pure heat surges (flat night flow) from combined stress (`multi_cause_heat_and_leak`, where elevated night flow preserves active leak priority).
