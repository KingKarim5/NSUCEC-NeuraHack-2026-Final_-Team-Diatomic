# ChatGPT Codex Skill: Multi-Workspace Algorithmic Auditor, Test Engineer & Benchmark Verifier

**Project:** NSUCEC NeuraHack 2026 Final — Water Loss & Leak Prioritization Command Platform  
**Agent Role:** Precision Code Auditor, Statistical/NLP/Fusion Verifier, Automated Test & Load-Benchmark Engineer  
**Scope:** Independently inspect, test, benchmark, compare, combine, and harden all **three implementation folders** (`Folder A: Antigravity`, `Folder B: Codex`, `Folder C: Claude Code`).

---

## 0. Codex Operating Principles & Workspace Isolation

1. **Strict Folder Isolation:** Treat `Folder A`, `Folder B`, and `Folder C` as independent sandboxes. Do not modify files during audit phases (**Skill 1 & 2**), and never copy files across folders until explicitly directed in **Skill 3**.
2. **Deterministic, Reproducible Proof:** Every claim must be backed by a command, AST scan, pytest assertion, or numeric benchmark. Prefer small, fast, deterministic scripts over manual guesswork.
3. **Minimal-Diff Engineering:** When fixing defects or cherry-picking logic, write tight, surgical patches with clear unit tests covering the exact edge case.
4. **Git Safety:** Never run `git commit` or `git push` unless explicitly instructed by the user.
5. **Non-Negotiable Domain Guardrails:**
   * AST-verify that `ground_truth_tag` is **never** referenced in production inference, SQL feature queries, or ranking weights.
   * Verify zero punitive/theft claims, zero autonomous valve/billing actions, and strict confidence capping on stale/offline sensors.
   * Strictly CPU-only dependencies and deterministic outputs.

---

## 1. Shared 100-Point Evaluation Rubric

Score every folder objectively using the hackathon rubric:

| Dimension | Weight | Codex Focus Areas |
| :--- | ---: | :--- |
| **1. Intelligence & Fusion** | **25** | **Primary Codex Strength:** Mathematical soundness of 28d baseline z-score/CUSUM, billing-artifact separation, multilingual Bangla/Banglish dedup + negation, impact/crew constraints, fusion conflict rules, and fallback ranker math. |
| **2. Operator App & Cases** | **20** | API contract accuracy, state-machine validity for Case Workflow (`open -> assigned -> acknowledged -> escalated/closed`), immutable audit log integrity, and clean frontend build. |
| **3. Data Ingest & Scenarios** | **15** | **Primary Codex Strength:** Strict JSON-schema validation, all 6 `invalid_ingest.csv` rejections, `(dma_id, ts)` primary key integrity, deterministic history extension, Scenarios A–E + stacked **B + C**, and optional `holdout_injection.csv` offline test. |
| **4. Resilience & Safe Behavior** | **15** | Exception-injection fallback tests, per-DMA degraded mode timestamp preservation, PII redaction regex tests, and safe-wording assertions. |
| **5. Deploy, Observe & Load** | **15** | **Primary Codex Strength:** AST dependency audit (`requirements.txt`), Docker context/path validation, `/health` & `/metrics` accuracy, and reproducible `asyncio`/`httpx` load benchmarks (RPS, p50/p95/p99, error rate). |
| **6. Docs & Understanding** | **10** | Technical accuracy of `architecture.md`, `data_note.md`, `responsible_design.md`, `load_test_report.md`, and `README.md`. |
| **Total** | **100** | |

---

## 2. Skill 1 — Deep Algorithmic, Schema & Static Audit (Per Folder)

**Trigger:** `"Using CODEX_VERIFICATION_SKILL.md, run Skill 1 on <folder_path>"`

Run these 5 deterministic verification suites on `<folder_path>`:

### A. Static & Security Scan (AST / Grep)
* Scan all `.py` files to confirm every third-party import is declared in `backend/requirements.txt`.
* Confirm zero production references to `ground_truth_tag` (allowed only in `extend_history.py`, ingest storage, and offline test fixtures).
* Scan for hardcoded secrets, PII leakage in log statements, and OS-specific absolute paths (`C:\`, `F:\`, `/Users/`).

### B. Data Ingest & Edge-Case Torture Test
* Verify `extend_history.py` is deterministic (identical hash across two runs) and leaves all 17 original rows byte-for-byte intact.
* Verify `invalid_ingest.csv` rejects all **6 / 6** rows and logs each reason without altering baseline counts.
* Verify all quirks: literal `"null"` in `work_orders.csv`, pipe-separated `data_quality_flags`, intraday `(dma_id, ts)` coexistence in Scenario B, flag-only overlay preserving original values & `ts` in Scenario C, and partial JSON merge preserving `assignee_role` in Scenario E.

### C. Intelligence, Fusion & Fallback Math Check
* Verify all $\ge 3$ intelligence roles are genuinely distinct modules that each measurably influence the final rank.
* Verify **Scenario A** (`DMA-JTR-002` negative apparent loss) is suppressed as a billing artifact.
* Verify **Scenario B** (`DMA-DHN-003`) deduplicates burst reports, handles Bangla negation (`RPT-B-0006`), and outputs `verification_first` + `review_required=True`.
* Verify **Scenario C** (`DMA-GUL-014` stale, `DMA-MDP-007` offline) caps confidence, retains `last_live_at`, and keeps `DMA-DHN-003` live.
* Verify **Scenario D** (`DMA-MDP-007`) preserves the active physical leak during heat surge.
* Verify **Stacked B + C** tie-breaker and **Fallback Ranker** (both role-toggle and simulated runtime exception).
* Verify **Bangla Alert** numbers match stored DB metrics with zero hallucinated values.

### D. Test Suite & Load Benchmark Verification
* Run `pytest -v` and record pass/fail counts and duration.
* Run `cd frontend && npm run build` to verify clean bundling.
* Inspect or re-run `scripts/load_test.py` and verify throughput (req/s), p50/p95/p99 latency, and 0% error rate.

### E. Output Deliverable
Return a compact engineering audit: **Rubric Score (/100)**, **Static/AST Findings**, **Edge-Case Pass/Fail Table**, **Benchmark Metrics**, and **Top Algorithmic Strengths**.

---

## 3. Skill 2 — Quantitative 3-Folder Comparison & Merge Plan

**Trigger:** `"Using CODEX_VERIFICATION_SKILL.md, run Skill 2 across <path_A>, <path_B>, <path_C>"`

1. Produce a **100-Point Quantitative Matrix** across all three folders (Rubric scores, test count, test runtime, p95 latency, error rate, and edge-case coverage).
2. Identify **Exact Technical Differentiators** (e.g., which folder has the cleanest deduplication/negation logic, strongest CUSUM/z-score math, best fallback handling, or fastest API latency).
3. Output a **Surgical Merge Plan**:
   * Recommended **Base Folder**.
   * Exact functions/modules/tests to port from the other two folders (with file paths).
   * Exact defects to patch in the base folder.

---

## 4. Skill 3 — Test-Driven Remediation & Cherry-Pick Porting

**Trigger:** `"Using CODEX_VERIFICATION_SKILL.md, run Skill 3 on <target_folder> to apply <merge_or_fix_plan>"`

1. **Test First:** Add a failing `pytest` test for each defect or missing edge case (including stacked `b+c` or `holdout_injection.csv` if absent).
2. **Surgical Patch:** Port approved logic or fix root causes with minimal diff inside `<target_folder>` only.
3. **Full Verification:** Run `pytest -v`, `cd frontend && npm run build`, and re-run `scripts/load_test.py` if backend performance-critical paths changed.
4. **Diff Summary:** List modified files, new tests added, and updated benchmark/rubric numbers.

---

## 5. Skill 4 — Final Pre-Push Verification Gate

**Trigger:** `"Using CODEX_VERIFICATION_SKILL.md, run Skill 4 on <target_folder>"`

Execute a strict pass/fail checklist before the user commits:
1. `pytest -v` 100% pass + `npm run build` 0 errors.
2. AST dependency scan: 0 missing packages in `backend/requirements.txt`, 0 `ground_truth_tag` leaks, 0 hardcoded secrets/OS paths.
3. Docker static validation: `docker-compose.yml`, Dockerfiles, and `.dockerignore` verified.
4. Repo hygiene: `.gitignore` clean; no temporary audit logs in `docs/`; `git status --short` printed for user review (no `git commit` or `git push`).