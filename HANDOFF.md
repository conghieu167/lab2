# MedFlow Clinic EMR (`lab-clinic-emr`) — AI Review & Execution Handoff

Welcome! This workspace contains the complete, self-contained specification, contracts, phased build plan, and machine-readable ground truth to **review and build Lab 2 (`MedFlow Clinic EMR`)**, an independent 94-endpoint clinical/pharmacy benchmark web application for `SAS-Crawler`.

---

## 1. Benchmark Purpose & Rules

- **Goal:** Provide a realistic multi-role, multi-origin benchmark completely orthogonal to Lab 1 (`lab-100-api` / HR-Ops Vietnamese SSR):
  - **Domain:** Clinic, Telemedicine, Lab Diagnostics & Pharmacy EMR (`MedFlow Clinic`).
  - **UI Language & Frontend:** **100% English** React + Vite + TypeScript SPA with modern SPA/DOM crawler challenges (`<clinic-quick-bar>` Open Shadow DOM, Radix/Headless portals, ARIA combobox, nested modal tabs, inner scrollable drawer, `contenteditable` SOAP editor, 55-row table, 3-step intake wizard, 2 valid empty pages).
  - **Backend & Ports:** Python FastAPI + Uvicorn + SQLite (`data/lab.db`) + JSONL traffic logger (`logs/traffic.jsonl`), running with **1 command (`python run_lab.py`)** on Windows without Docker:
    - `http://127.0.0.1:5000`: React SPA + REST `/api/v2/*` + WebSocket `/ws/consult/{room_id}` + SSE `/api/v2/stream/triage-queue`
    - `http://127.0.0.1:5001`: GraphQL `POST /graphql` (single queries, mutations, and JSON array query batches)
    - `http://127.0.0.1:5002`: Cross-origin DICOM/X-ray iframe (`/viewer/dicom/{id}` + `:5002` JSON APIs + `postMessage` bridge) + Mock OIDC SSO IdP (`/sso/authorize`, `/sso/login`, `/sso/token`, `/sso/userinfo`)
- **Zero Crawler-Side Hardcoding:** This project is strictly a standalone test target. Never suggest or embed Lab-2-specific rules inside `SAS-Crawler`.

---

## 2. Reading Order & Package Map

Read files in this order before writing code:

1. [HANDOFF.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/HANDOFF.md) *(this file)* — overview, constraints, review checklist, Definition of Done.
2. [2026-12-06-medflow-clinic-lab-design.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/docs/superpowers/specs/2026-12-06-medflow-clinic-lab-design.md) — approved architectural design spec (roles, pre-seeded data, 94 APIs, 5 traps, multi-mode grading).
3. [sas-crawler-contracts.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/docs/sas-crawler-contracts.md) — exact `SAS-Crawler` Excel/JSON/ObjectRef/cookie/CORS/SQLite contracts (no need to inspect `SAS-Crawler` separately).
4. [ground-truth/apis.json](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/ground-truth/apis.json) — authoritative catalog of all 94 endpoints (`M01`–`M94`) with tiers, roles, security tags, and trap IDs.
5. [ground-truth/noise_traps.json](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/ground-truth/noise_traps.json) — 3 non-overlapping polling traps, 5 safety traps (`TRAP-01..05`), and HTML document paths (`ignored_html_paths`).
6. [docs/implementation-plan.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/docs/implementation-plan.md) — step-by-step 6-phase build plan with exact filenames and per-phase verification gates.

---

## 3. Non-Negotiable Compatibility Invariants (Already Solved in Spec — Do NOT Regress!)

A prior builder check audited this spec directly against `SAS-Crawler`'s Go crawler engine. Preserve every invariant below:

1. **Always use `127.0.0.1` (NEVER `localhost`):**
   - `apis.json`, `permission_matrix.xlsx`, `accounts.xlsx`, `accounts_with_otp.xlsx`, Uvicorn binds, and CORS must exclusively use `http://127.0.0.1:5000..5002`.
   - Login on `:5000` issues a host-only cookie (`SameSite=Lax`, `HttpOnly=True`, `Secure=False`) shared automatically with `:5001` GraphQL (`allow_credentials=True`).
2. **Integer REST Path IDs for `PeerChecks` (`ObjectRef`):**
   - REST URL path `{id}` parameters MUST be pure integers (`1`, `2`, `6001`, `3001`, `5001`, `101`) so `SAS-Crawler`'s `ObjectRef()` detects them cleanly.
   - Keep `PAT-001`, `CLM-6001`, `LAB-3001` strictly as JSON/UI display codes (`code` / `mrn`), never in REST URL paths.
   - Ensure Patient Alice (`id=1`) has clickable UI links on `/patient/dashboard` that fetch `GET /api/v2/patients/1/records` (`V-IDOR-1`), `GET /api/v2/patients/1/prescriptions` (`TN-IDOR-1`), and `GET /api/v2/insurance-claims/6001` (`V-IDOR-2`) so Patient Bob (`id=2`) runs peer checks automatically.
3. **`accounts.xlsx` Rules:**
   - **Omit `anonymous`** from `accounts.xlsx` (8 authenticated rows only: `Patient` x2 + 6 staff roles). Include `anonymous` ONLY as a role column in `permission_matrix.xlsx`.
   - Keep `doctor_otp@medflow.test` isolated as role `Specialist` in `accounts_with_otp.xlsx` (row 9), never inside `Doctor` (avoids unintended peer collisions or OTP login stalls). Keep `M04` (`/api/v2/auth/otp/verify`) reachable via an in-app `"Verify 2FA Setup"` modal displaying deterministic hint `246810`.
4. **`permission_matrix.xlsx` GraphQL Deduplication:**
   - Collapse `M80`–`M86` (`POST /graphql` on `http://127.0.0.1:5001`) into **1 combined matrix row** in `permission_matrix.xlsx` using the union of allowed roles so `SAS-Crawler`'s `ParseTargetsExcel` does not throw `"Duplicate target has conflicting expected_result"`. Keep individual GraphQL operations tracked in `ground-truth/apis.json`.
5. **HTML Navigation vs API Inventory & Non-Overlapping Noise:**
   - `/viewer/dicom/{id}` and `/sso/authorize` remain live HTML endpoints on `:5002`, listed in `noise_traps.json -> ignored_html_paths`, NOT in `apis.json`.
   - `polling_traps` (`/api/v2/telemetry/heartbeat`, `/api/v2/notifications/poll`, `/api/v2/imaging/{id}/tile-prefetch`) MUST NOT overlap with any of the 94 endpoints in `apis.json`.
6. **Immutable-Column `seed_manifest.json` & No HTTP 500 on One-Shot Replay:**
   - Hash only immutable identity/ownership columns of `is_seeded = 1` rows in `data/seed_manifest.json` so valid Tier-2 updates to mutable fields do not fail `seeded_data_intact`.
   - One-shot mutations (`M17`, `M47`, `M60`, `M69`, `M75`, `M76`, `M92`, `M94`) must return clean domain `409 Conflict` (or `403` on traps) on replay — NEVER an uncaught `500`.

---

## 4. Instructions for the Reviewing & Executing AI

1. **First (Review Pass):** Read `2026-12-06-medflow-clinic-lab-design.md`, `sas-crawler-contracts.md`, `ground-truth/apis.json`, `ground-truth/noise_traps.json`, and `docs/implementation-plan.md`. Check for any remaining schema gaps, dependency snags on Windows, or missing UI-to-API triggers before coding. Report any findings concisely to the user (or proceed immediately if they asked you to build).
2. **Execute Build:** Follow Phases 1–6 in [docs/implementation-plan.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/docs/implementation-plan.md), verifying each phase before moving to the next.
3. **Definition of Done (must ALL pass cleanly at the end):**
   - `python run_lab.py --seed-only` and `python run_lab.py --reset` run cleanly and produce `data/lab.db`, `data/seed_manifest.json`, `ground-truth/accounts.xlsx`, `ground-truth/accounts_with_otp.xlsx`, `ground-truth/permission_matrix.xlsx`, and `fixtures/lab_pdfs/*.pdf` (`> 520 KiB` each).
   - `pytest` passes all 4 test files (`test_seed_and_reset.py`, `test_api_contract.py`, `test_security_and_traps.py`, `test_evaluate.py`).
   - `cd frontend && npm run build` exits `0` with zero TypeScript errors and outputs `frontend/dist/`.
   - Live smoke test of `python run_lab.py` confirms `:5000` (SPA + REST + WS + SSE), `:5001` (GraphQL single/mutation/batch with shared `127.0.0.1` cookie), and `:5002` (DICOM iframe + Mock SSO) work end-to-end.
   - `ground-truth/accounts.xlsx` and `ground-truth/permission_matrix.xlsx` validate cleanly with zero errors against `SAS-Crawler`'s Excel parser (if `../SAS-Crawler` is present alongside this folder).
