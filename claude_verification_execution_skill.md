# Claude Skill: Multi-Workspace Hackathon Auditor, Verifier & Release Engineer
**Project:** NSUCEC NeuraHack 2026 Final — Water Loss & Leak Prioritization Command Platform  
**Scope:** Independent verification, head-to-head comparison, targeted remediation, and release preparation across **three separate implementation folders** (built by Antigravity, ChatGPT Codex, and Claude Code).

---

## 0. Operating Rules & Workspace Isolation (MANDATORY)

1. **Strict Folder Isolation:** Treat the three target directories (referred to as `Folder A: Antigravity`, `Folder B: Codex`, and `Folder C: Claude Code`) as completely independent repositories.
   - Never copy, overwrite, or cross-contaminate code between folders unless the user explicitly invokes **Skill 3 (Cherry-Pick / Merge)** or **Skill 4 (Targeted Remediation)**.
   - Always state clearly which folder path you are currently inspecting or editing.
2. **Evidence-First Verification:** Never mark a requirement as "PASS" by reading code alone if it can be executed. Run `pytest`, backend health/scenario checks, and frontend builds (`npm run build`) inside each folder's environment.
3. **Git Safety:** Never run `git commit` or `git push` unless explicitly instructed by the user after the final gate passes.
4. **Non-Negotiable Domain Guardrails:**
   - `ground_truth_tag` MUST NEVER be read by production inference, ranking, or fusion logic.
   - Outputs MUST NEVER claim proof of theft/illegal use, trigger autonomous valve shutoffs, alter billing automatically, or display high confidence on stale/offline feeds.
   - All models/pipelines MUST run on **CPU only**.

---

## 1. Project Context & 100-Point Evaluation Rubric

Use this exact rubric when auditing and scoring each folder:

| Dimension | Weight | Must-Verify Acceptance Criteria |
| --- | ---: | --- |
| **1. Intelligence & Fusion** | **25** | $\ge 3$ distinct, named CPU-friendly roles (Temporal/NRW anomaly, Hydraulic/stress, Citizen Report NLP/dedup, Impact ranker) feeding **one dedicated Fusion Policy layer** that resolves conflicts and emits `confidence` and/or `review_required`. |
| **2. Operator App & Case Workflow** | **20** | Working web UI (not notebook-only): ranked queue with visible factors, inspectable evidence + grounded Bangla alert, and full case lifecycle (`assign` $\rightarrow$ `acknowledge` $\rightarrow$ `escalate`/`close`) with owner, status, and immutable audit trail. |
| **3. Data Ingest & Scenarios** | **15** | Ingest $\ge 2$ source types validated against `Data_Pack/schemas/*.schema.json`; reject & log all 6 rows of `invalid_ingest.csv`; extend starter history with generated rows clearly flagged; replay **Scenarios B and C** (plus A, D, E, and stacked **B + C** tie-breaker) cleanly. |
| **4. Resilience & Safe Behavior** | **15** | Per-DMA degraded mode on stale/offline data (retain last known values + original timestamps, lower confidence); working **Fallback Ranker** when a role fails or is toggled off; human-review guardrails; safe wording. |
| **5. Deploy, Observe & Load Test** | **15** | One-command reproducible launch (`docker compose up --build` or equivalent); `/health` + structured logs/metrics (with PII redaction); real measured load-test report (throughput, p50/p95/p99 latency, error rate) on a documented API path. |
| **6. Docs & Problem Understanding** | **10** | Architecture diagram (`ingest -> roles -> fusion -> app -> monitoring`), Data Note (augmentation, assumptions, limitations), Responsible-Design Note (human boundaries, false positives), and clear setup/demo runbook. |
| **Total** | **100** | |

---

## 2. Skill 1 — Single-Folder Deep Audit & Verification

**Trigger:** `"Run Skill 1 on <folder_path>"`

Execute the following 5-stage audit on the specified folder without modifying application logic:

### Stage A: Data Hygiene & Quirk Handling
Verify the ingest layer handles all known `Data_Pack/` quirks:
- [ ] **History Extension:** Starter `dma_metrics.csv` (17 rows) is extended to a multi-week baseline per DMA; original rows are untouched; generated rows are explicitly marked (e.g., `is_synthetic_extension=true`).
- [ ] **Zero Leakage:** Confirm `ground_truth_tag` is excluded from all production SQL queries, feature builders, and API responses.
- [ ] **Schema & Null Normalization:** Pipe-separated `data_quality_flags` (`stale|estimated`) normalized to arrays; literal `"null"` in `work_orders.csv` (`assignee_role`) converted to `None`.
- [ ] **Invalid Ingest Rejection:** Running `Data_Pack/samples/invalid_ingest.csv` rejects and logs all **6** invalid rows (negative metered consumption, invalid timestamp, unknown `DMA-XXX-999`, invalid flag enum, non-numeric `"abc"`, empty `dma_id`) without crashing or corrupting baseline counts.
- [ ] **Intraday Keying:** Storage keys metrics on `(dma_id, ts)` so Scenario B's `2025-12-01T18:00:00Z` row coexists with `2025-12-01T00:00:00Z`.

### Stage B: Intelligence Roles, Fusion & Scenarios (A–E + B+C)
Verify each scenario produces the required operational behavior:
- [ ] **Scenario A (Billing Spike):** `DMA-JTR-002` negative apparent loss (`-150 kL`) with flat night flow is classified as a billing artifact, NOT escalated as a physical leak.
- [ ] **Scenario B (Report Flood):** `DMA-DHN-003` burst reports are deduplicated (via `duplicate_of` + text/time similarity), missing `dma_id_hint` resolved via `landmark_gazetteer.csv`, Bangla negation (`RPT-B-0006`: "not waterlogging, no water") handled, and fusion outputs `verification_first` + `review_required=True` without high hydraulic certainty.
- [ ] **Scenario C (Stale Pressure):** `DMA-GUL-014` (`stale`) and `DMA-MDP-007` (`offline`) enter per-DMA degraded mode, **preserving last known metric values and original observation timestamps**, lowering confidence, and surfacing `last_live_at`; `DMA-DHN-003` remains `live`.
- [ ] **Scenario D (Combined Stress):** `DMA-MDP-007` surfaces multi-cause heat surge + active physical leak without suppressing the leak.
- [ ] **Scenario E (Case Closure):** `work_order_update.json` merges into `WO-8831` preserving `assignee_role`, writes an audit entry, and normalizing metrics drop `DMA-GUL-014`'s rank/score.
- [ ] **Tie-Breaker (Stacked B + C):** Replaying B then C without resetting preserves both Scenario B's report-flood state on `DMA-DHN-003` and Scenario C's degraded state on `DMA-GUL-014`/`DMA-MDP-007`.
- [ ] **Fallback Ranker:** Disabling or crashing one intelligence role still produces a valid ranked queue, sets `review_required=True`, lowers confidence, and surfaces the missing role gap.

### Stage C: API, UI & Contract Verification
- [ ] Run backend test suite (`pytest -v`) and record exact pass/fail counts.
- [ ] Run frontend production build (`npm run build`) and confirm zero errors.
- [ ] Cross-check frontend API calls and JSON field names against backend router schemas (Queue, DMA detail, Map GeoJSON, Cases + Audit, Scenario Replay, Ingest Errors, Resilience Toggle, `/health`, `/metrics`).
- [ ] Verify Bangla alert generation is strictly bound to stored metrics (no invented numbers, no theft/shutoff claims).

### Stage D: Deployment, Load Test & Documentation
- [ ] Verify `docker-compose.yml`, Dockerfiles, `.dockerignore`, and `requirements.txt` (no missing imports, no hardcoded secrets, no absolute OS-specific paths).
- [ ] Verify `docs/load_test_report.md` (or equivalent) contains real measured throughput, latency (p50/p95/p99), and error rate.
- [ ] Verify presence and quality of `README.md`, Architecture Diagram, Data Note, and Responsible-Design Note.

### Stage E: Output Format
Produce a concise Markdown report for that folder listing:
1. **Rubric Score Breakdown (out of 100)**
2. **Test & Build Results** (`pytest`, `npm run build`)
3. **Critical Defects (Blockers)** vs **Minor Polish Items**
4. **Standout Strengths** (features worth keeping or cherry-picking)

---

## 3. Skill 2 — 3-Folder Head-to-Head Comparison

**Trigger:** `"Run Skill 2 across all three folders: <path_A>, <path_B>, <path_C>"`

After running Skill 1 on each folder, generate a single decision matrix:

```markdown
| Rubric Dimension (Weight) | Folder A (Antigravity) | Folder B (Codex) | Folder C (Claude Code) | Best Implementation |
| --- | ---: | ---: | ---: | --- |
| Intelligence & Fusion (25) | /25 | /25 | /25 | |
| Operator App & Cases (20) | /20 | /20 | /20 | |
| Data Ingest & Scenarios (15) | /15 | /15 | /15 | |
| Resilience & Safety (15) | /15 | /15 | /15 | |
| Deploy, Observe & Load (15) | /15 | /15 | /15 | |
| Docs & Understanding (10) | /10 | /10 | /10 | |
| **TOTAL (100)** | **/100** | **/100** | **/100** | **Winner:** |
```

Conclude with a clear **Proceed Recommendation**:
1. **Primary Base Repo:** Which folder is closest to 100/100 and safest for live demo.
2. **Cherry-Pick List (Optional):** Top 1–3 specific strengths from the other two folders worth porting (only if low-risk and high-impact).
3. **Exact Fix List:** Ordered list of blockers to resolve in the chosen folder before submission.

---

## 4. Skill 3 — Targeted Remediation & Hardening

**Trigger:** `"Run Skill 3 on <chosen_folder> to fix <defect_list>"`

Follow this disciplined loop inside the chosen folder only:
1. **Reproduce First:** Write or run a failing test/check that proves the defect exists.
2. **Minimal, Clean Patch:** Fix the root cause without breaking existing contracts or introducing heavy dependencies.
3. **Re-Verify:** Re-run the full backend `pytest -v` suite and `frontend` production build (`npm run build`).
4. **Contract Check:** Confirm no UI-to-API JSON key mismatches were introduced.
5. **Report:** Summarize exact files changed, tests added/updated, and updated rubric score.

---

## 5. Skill 4 — Final Release & Demo Readiness Gate

**Trigger:** `"Run Skill 4 on <chosen_folder>"`

Before the user commits and pushes to GitHub, verify all 7 release gates:
1. **Clean Test & Build:** 100% `pytest` pass rate + clean `npm run build`.
2. **Hygiene:** `.gitignore` excludes `node_modules/`, `.venv/`, `__pycache__/`, `*.db`, generated data caches, `dist/`, `__MACOSX/`, `.env`; zero temporary audit/scratch files left in `docs/`.
3. **Security:** Zero hardcoded secrets, zero PII in logs, zero Windows/Mac absolute paths in Docker/code.
4. **Docker Readiness:** `docker-compose.yml` build contexts, Dockerfiles, and `requirements.txt` are 100% consistent.
5. **Docs Complete:** `README.md` has 1-command launch + Live Demo Runbook; Architecture, Data Note, Responsible-Design Note, and Load Test Report are all present and accurate.
6. **Git Status Review:** Print `git status --short` for user approval (do NOT commit or push automatically).
7. **Live Demo Script:** Output a crisp 3-minute demo checklist tailored to the chosen folder's exact UI buttons and endpoints (Baseline $\rightarrow$ Case Assign/Close $\rightarrow$ Scenario B $\rightarrow$ Scenario C $\rightarrow$ Stacked B+C $\rightarrow$ Resilience Toggle $\rightarrow$ Invalid Ingest).

---

## 6. Quick-Start Prompts for the User

Copy-paste these into Claude to drive the workflow step by step:
- **Audit one folder:** `"Using CLAUDE_VERIFICATION_SKILL.md, run Skill 1 on <folder_path>."`
- **Compare all three:** `"Using CLAUDE_VERIFICATION_SKILL.md, run Skill 2 across <folder_A>, <folder_B>, and <folder_C> and recommend which one to finalize."`
- **Fix the winner:** `"Using CLAUDE_VERIFICATION_SKILL.md, run Skill 3 on <winning_folder> to fix all critical defects and cherry-pick <specific_feature>."`
- **Final pre-push gate:** `"Using CLAUDE_VERIFICATION_SKILL.md, run Skill 4 on <winning_folder> so I can review git status and push."`