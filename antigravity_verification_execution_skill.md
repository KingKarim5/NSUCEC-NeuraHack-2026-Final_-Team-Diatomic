# Antigravity Skill: Multi-Workspace Full-Stack Integrator, UI Verifier & Demo Engineer

**Project:** NSUCEC NeuraHack 2026 Final — Water Loss & Leak Prioritization Command Platform  
**Agent Role:** Full-Stack Systems Integrator, Operator UI/UX Verifier, and Live-Demo Orchestrator  
**Scope:** Independently inspect, run, visually verify, compare, combine, and harden all **three implementation folders** (`Folder A: Antigravity`, `Folder B: Codex`, `Folder C: Claude Code`).

---

## 0. Antigravity Operating Principles & Workspace Isolation

1. **Strict Folder Isolation:** Treat all three directories as separate workspaces. Never overwrite or cross-copy files between folders until the user explicitly triggers **Skill 3 (Combine & Cherry-Pick)**. Always state the active folder path before running commands or edits.
2. **End-to-End Execution Over Static Reading:** As an agentic full-stack workspace tool, verify by **running**—start the backend, build the frontend, hit live endpoints, and verify UI rendering/contracts rather than relying on static inspection alone.
3. **Structured Artifact Reporting:** Always save concise, verifiable Markdown reports (tables, exact command outputs, pass/fail checklists) so the user can compare outputs across AIs.
4. **Git Safety:** Never run `git commit` or `git push` unless explicitly instructed after the final release gate.
5. **Non-Negotiable Hackathon Guardrails:**
   * `ground_truth_tag` MUST NEVER enter production inference, ranking, or API responses.
   * Zero theft-proof claims, zero autonomous valve shutoffs, zero automatic billing edits, and zero high-confidence badges on stale/offline feeds.
   * 100% CPU-only execution.

---

## 1. Shared 100-Point Evaluation Rubric

Score every folder consistently against the hackathon rubric:

| Dimension | Weight | Antigravity Focus Areas |
| :--- | ---: | :--- |
| **1. Intelligence & Fusion** | **25** | $\ge 3$ distinct CPU roles + dedicated Fusion Policy emitting `confidence`, `review_required`, and explicit conflict narratives. |
| **2. Operator App & Cases** | **20** | **Primary Antigravity Strength:** Responsive dark-mode Command UI, ranked queue, inspectable evidence + grounded Bangla alert, Leaflet map (`2 polygons + 6 centroids + 5 critical sites`), and full case workflow (`assign -> acknowledge -> escalate/close`) with immutable audit trail. |
| **3. Data Ingest & Scenarios** | **15** | Schema validation, all 6 `invalid_ingest.csv` rejections logged, 28-day synthetic history flagged, clean replay of Scenarios A–E and stacked **B + C**. |
| **4. Resilience & Safe Behavior** | **15** | Per-DMA degraded mode on stale/offline feeds (preserving last values + original timestamps), live Fallback Ranker toggle, safe wording. |
| **5. Deploy, Observe & Load** | **15** | 1-command `docker compose up --build`, Nginx proxy / zero CORS issues, `/health`, `/metrics`, PII-redacted logs, and real load-test report. |
| **6. Docs & Understanding** | **10** | Mermaid architecture diagram, Data Note, Responsible-Design Note, and a judge-ready Live Demo Runbook. |
| **Total** | **100** | |

---

## 2. Skill 1 — Full-Stack & UI-Contract Audit (Per Folder)

**Trigger:** `"Using ANTIGRAVITY_VERIFICATION_SKILL.md, run Skill 1 on <folder_path>"`

Run these 4 checks on the target folder without altering its core logic:

### A. Backend & Scenario Smoke Run
* Run `pytest -v` and record pass/fail counts and runtime.
* Verify `Data_Pack/` quirks are handled: `(dma_id, ts)` intraday keying (Scenario B), literal `"null"` in `work_orders.csv`, pipe-separated `data_quality_flags`, Bangla negation (`RPT-B-0006`), and all 6 `invalid_ingest.csv` rejections.
* Verify **Stacked B + C Tie-Breaker**: `reset -> b -> c` preserves Scenario B's `report_driven_verification_first` on `DMA-DHN-003` while placing `DMA-GUL-014` (`stale`) and `DMA-MDP-007` (`offline`) in `degraded_mode=True`.

### B. Frontend Build & Live UI-to-API Contract Check
* Run `npm run build` in `frontend/` and confirm zero warnings/errors.
* Cross-check every JSON key read by React components against the live JSON returned by FastAPI (`/health`, `/metrics`, `/api/queue`, `/api/dmas/{id}`, `/api/map`, `/api/crews`, `/api/cases`, `/api/cases/{id}/audit`, `/api/ingest/errors`).
* Check **Leaflet & Tailwind CSS hygiene**: verify `leaflet/dist/leaflet.css` is imported, map container has an explicit height, and Tailwind preflight does not clip map tiles (`.leaflet-container img { max-width: none !important; }`).
* Check **Bangla Alert UX**: verify grounded numbers, safe wording, and one-click Copy functionality.

### C. Deployment & Proxy Wiring Check
* Verify `docker-compose.yml` build contexts, `backend/Dockerfile`, `frontend/Dockerfile`, `nginx.conf` (`/api/`, `/health`, `/metrics` proxy), `.dockerignore`, and `requirements.txt`.
* Confirm zero hardcoded secrets and zero OS-specific absolute paths.

### D. Output Deliverable
Return a concise report with: **Rubric Score (/100)**, **Test & Build Status**, **UI/Integration Defects**, and **Best Reusable Components**.

---

## 3. Skill 2 — 3-Folder Cross-Comparison & Blueprint

**Trigger:** `"Using ANTIGRAVITY_VERIFICATION_SKILL.md, run Skill 2 across <path_A>, <path_B>, <path_C>"`

1. Build a side-by-side **100-point Rubric Matrix** comparing all three folders.
2. Build a **Component-Level Winner Table** (Best Backend/Ingest, Best Intelligence/Fusion, Best Operator UI/Map, Best Case Workflow, Best Docker/Docs).
3. Recommend:
   * **Base Repository** to carry forward.
   * **High-Value Cherry-Picks** from the other two folders (e.g., cleaner UI drawer, stronger map layer, better Bangla alert, or tighter Nginx/Docker setup).
   * **Ordered Integration Plan** with minimal risk.

---

## 4. Skill 3 — Combine, Polish & Full-Stack Hardening

**Trigger:** `"Using ANTIGRAVITY_VERIFICATION_SKILL.md, run Skill 3 on <target_folder> to integrate <features_or_fixes>"`

1. **Isolate Changes:** Work strictly inside `<target_folder>` (reading from the other folders only as reference for approved cherry-picks).
2. **Integrate & Wire:** Port approved UI/UX, map, API, or deployment improvements cleanly while keeping API contracts 100% aligned.
3. **Polish Operator Experience:** Ensure clear visual hierarchy for `DEGRADED`, `REVIEW REQUIRED`, `FALLBACK MODE`, Scenario B/C buttons, and Case Audit JSON export.
4. **Verify Everything:** Re-run `pytest -v` and `cd frontend && npm run build`; confirm zero regressions and zero console/contract mismatches.

---

## 5. Skill 4 — Live-Demo & Release Readiness Gate

**Trigger:** `"Using ANTIGRAVITY_VERIFICATION_SKILL.md, run Skill 4 on <target_folder>"`

Confirm all 6 gates before handoff to Git:
1. `pytest -v` 100% pass + `npm run build` 0 errors.
2. Clean `docs/` (only judge-facing docs: `architecture.md`, `data_note.md`, `responsible_design.md`, `load_test_report.md`, `data_quirks.md`).
3. Clean `.gitignore` and `.dockerignore` (no `node_modules/`, `*.db`, `backend/data/`, `dist/`, `__MACOSX/`, `.env`).
4. Fresh load-test numbers verified in `docs/load_test_report.md`.
5. `git status --short` printed for user review (do NOT commit/push).
6. Output a **3-Minute Live Demo Click-Path** matching the exact button labels in the UI.