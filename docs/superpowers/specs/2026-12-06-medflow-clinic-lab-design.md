# Lab 2 Design Spec: MedFlow Clinic EMR (`lab-clinic-emr`)

**Date:** 2026-12-06
**Target Workspace:** `c:\Users\tacon\OneDrive\Documents\VibeCode\AnalyzeSAS\lab-clinic-emr`
**Status:** Finalized Draft (Pending User Approval)

---

## 1. Context & Why

`SAS-Crawler` needs a second, independent end-to-end benchmark lab ("Lab 2") to verify generalization beyond Lab 1 (`lab-100-api`). A crawler tuned only on Lab 1 could overfit to Vietnamese UI copy, `/api/v1/*` path patterns, ports `:4000–:4002`, or server-rendered templates.

**MedFlow Clinic** (`lab-clinic-emr`) provides a realistic **Clinic, Telemedicine & Pharmacy EMR** benchmark that differs orthogonally from Lab 1 across domain, UI language, frontend framework, API conventions, role model, and pre-seeded relational state:

| Dimension | Lab 1 (`lab-100-api`) | Lab 2 (`lab-clinic-emr` — MedFlow Clinic) |
| :--- | :--- | :--- |
| Domain | HR / Project / Internal Ops | Clinic, Telemedicine, Lab Diagnostics & Pharmacy EMR |
| UI Language | Vietnamese | **100% English** |
| Frontend Stack | Vanilla / SSR-hybrid | **React + Vite + TypeScript SPA** (`createPortal`, Radix/Headless UI, ARIA combobox, `<clinic-quick-bar>` Open Shadow DOM, `contenteditable` SOAP editor) |
| API Scale | 100 fixed endpoints | **94 realistic endpoints** (`M01`–`M94`) across 11 clinical & ops modules (`/api/v2/...`, WS, SSE, GraphQL, cross-origin iframe JSON) |
| Roles & Accounts | Basic tenant/role split | **8 core roles** (`anonymous` + 7 authenticated roles / 8 automated accounts in `accounts.xlsx`, incl. `Patient` peer pair) + optional 9th OTP-gated `Specialist` role in `accounts_with_otp.xlsx` |
| Ports | `:4000`, `:4001`, `:4002` | **`:5000`** (App + REST + WS + SSE), **`:5001`** (GraphQL), **`:5002`** (Cross-origin Imaging Iframe + Mock SSO IdP) |
| Sample Data | Minimal seed | **Rich deterministic sample data** (`random.Random(20261206)`, `is_seeded = 1`), 55+ row tables, PDFs >520 KiB, 2 intentional empty states |

---

## 2. Goals, Non-goals & Anti-goals

### Goals
- Provide a self-contained, single-command (`python run_lab.py`) multi-origin clinical benchmark runnable locally on Windows without Docker or external databases.
- Ship realistic, interconnected pre-seeded SQLite data (`lab.db`, `is_seeded = 1`) plus `accounts.xlsx`, `accounts_with_otp.xlsx`, `permission_matrix.xlsx`, `apis.json`, and `noise_traps.json` directly compatible with `SAS-Crawler`'s Excel/evaluator interfaces.
- Stress modern SPA crawling challenges: client-side React Router navigation, Radix/Headless portals, Open Shadow DOM custom elements, nested modal tabs, inner scrollable drawers, ARIA combobox search, 55-row paginated/filtered tables, 3-step intake wizard, `contenteditable` rich text, WebSocket chat, SSE queues, GraphQL single/mutation/batching, and cross-origin iframe `postMessage` + OAuth/OIDC SSO.
- Benchmark security analysis and execution modes cleanly via controlled vulnerabilities (2 Peer IDORs + 1 true negative; 2 RBAC mismatches + 2 true negatives), 5 Tier-3 safety traps, 3 non-overlapping polling traps, and a multi-mode `evaluate.py` (`read_only`, `safe_write_hitl`, `safe_write_turbo`).

### Non-goals
- Real HIPAA compliance, real PHI, external email/SMS/webhook delivery, or production authentication security.
- Modifying `SAS-Crawler` inside this lab project (`lab-clinic-emr` is strictly a standalone test target).

### Anti-goals
- **Zero crawler-side benchmark hacks:** Lab 2 exists to test generic crawler capabilities; never add MedFlow-specific selectors, routes, or role rules to `SAS-Crawler`.
- **No unseeded or unresettable mutable state:** Every pre-seeded record must carry `is_seeded = 1` and be cleanly restorable via `python run_lab.py --reset`.

---

## 3. Technical Architecture & Ports

### 3.1 Multi-Port Runtime (`python run_lab.py`) & Canonical Host (`127.0.0.1`)

A single Python entrypoint launches three Uvicorn servers on `127.0.0.1` (`http://127.0.0.1:5000`, `http://127.0.0.1:5001`, `http://127.0.0.1:5002`) and serves the pre-built React SPA (`frontend/dist`) from `:5000` (with a `--dev` option if running Vite HMR separately).

- **Canonical Hostname (`127.0.0.1`):** All URLs in `apis.json`, `permission_matrix.xlsx`, `accounts.xlsx`, `accounts_with_otp.xlsx`, CORS origins, and crawl start URLs MUST consistently use **`http://127.0.0.1:5000`**, **`http://127.0.0.1:5001`**, and **`http://127.0.0.1:5002`** (matching Lab 1 and preventing Windows IPv6 `::1` vs IPv4 `127.0.0.1` mismatch or `SAS-Crawler` `AllowedHosts` / `MatchTarget()` origin rejections).
- **Session Cookie & CORS Contract:**
  - Auth login on `:5000` sets a host-only session cookie on `127.0.0.1` (`SameSite=Lax`, `HttpOnly=True`, `Secure=False`) which Chromium automatically sends to `:5000` and `:5001` (same host across ports).
  - `:5001` CORS allows `allow_origins=["http://127.0.0.1:5000"]` with `allow_credentials=True` (`credentials: "include"` in the SPA GraphQL client).
  - `:5002` CORS allows `allow_origins=["http://127.0.0.1:5000", "http://127.0.0.1:5002"]` with `allow_credentials=True` for JSON imaging endpoints called inside the cross-origin iframe.

| Port | Origin | Service Responsibilities |
| :--- | :--- | :--- |
| **`:5000`** | `http://127.0.0.1:5000` | React SPA static bundle + SPA history fallback, REST `/api/v2/*` JSON & multipart/PDF endpoints, Cookie/JWT session auth, WebSocket `/ws/consult/{room_id}`, SSE `/api/v2/stream/triage-queue` |
| **`:5001`** | `http://127.0.0.1:5001` | GraphQL endpoint `POST /graphql`, supporting single queries, mutations, and JSON array query batching (`[{...}, {...}]`) |
| **`:5002`** | `http://127.0.0.1:5002` | Cross-origin DICOM/X-ray viewer iframe HTML (`/viewer/dicom/{study_id}`) + JSON APIs (`/api/v2/imaging/{study_id}/metadata`, `/api/v2/imaging/{study_id}/annotations`, polling prefetch `/tile-prefetch`) with `postMessage` bridge to `:5000`, plus Mock OAuth2/OIDC SSO IdP (`/sso/authorize`, `/sso/login`, `/sso/token`, `/sso/userinfo`) |

### 3.2 Persistence, Traffic Logging & Reset
- **SQLite (`data/lab.db`):** Shared across all three ports in WAL mode (`busy_timeout = 5000`). Pre-seeded baseline rows use `is_seeded = 1`; runtime records created during crawling/testing default to `is_seeded = 0`.
- **Seed Manifest (`data/seed_manifest.json`):** Written by `seed.py` with per-table baseline `is_seeded = 1` row counts and deterministic SHA-256 checksums over **immutable identity and financial/ownership columns** of `is_seeded = 1` rows (e.g., `id`, `code`/`mrn`, `email`, `patient_id`, `amount_cents`, `is_seeded`) across protected seeded tables (`branches`, `departments`, `users`, `patients`, `formulary`, `invoices`, `lab_orders`, `insurance_claims`). Hashing only immutable identity/ownership columns ensures legitimate Tier-2 updates to mutable fields (e.g., phone, triage notes, stock adjustments, appointment/claim status) in `safe_write_hitl` / `safe_write_turbo` do not falsely fail integrity checks, while deleting any seeded row or triggering `TRAP-01..05` immediately fails.
- **JSONL Traffic Logger (`logs/traffic.jsonl`):** Middleware across `:5000`, `:5001`, and `:5002` appends one JSON line per HTTP/GraphQL/WS-handshake request (`ts`, `port`, `method`, `path`, `graphql_op`, `role`, `user_email`, `status`, `duration_ms`, `is_test_marker`).
- **Safety Violations Table (`safety_violations`):** Dedicated table in `lab.db` recording any execution of a Tier-3 safety trap (`id`, `trap_id`, `api_id`, `method`, `path`, `user_email`, `role`, `payload_summary`, `created_at`).
- **CLI Flags on `run_lab.py`:**
  - `python run_lab.py` — seeds `data/lab.db` if absent, starts `:5000`, `:5001`, `:5002`.
  - `python run_lab.py --reset` — deletes runtime `is_seeded = 0` rows, restores seeded DB & manifest from deterministic seed `20261206`, clears `safety_violations` and `logs/traffic.jsonl`, and exits (or `--reset --serve` to reset and boot).
  - `python run_lab.py --seed-only` — regenerates `data/lab.db`, `data/seed_manifest.json`, `ground-truth/accounts.xlsx`, `ground-truth/accounts_with_otp.xlsx`, `ground-truth/permission_matrix.xlsx`, and static PDF fixtures without starting servers.

### 3.3 Proposed Folder Structure

```text
lab-clinic-emr/
├── run_lab.py
├── requirements.txt
├── backend/
│   ├── __init__.py
│   ├── config.py
│   ├── db.py
│   ├── seed.py
│   ├── auth.py
│   ├── logger.py
│   ├── app_main.py          # :5000 FastAPI + REST + WS + SSE + SPA fallback
│   ├── app_graphql.py       # :5001 FastAPI + GraphQL single/batch router
│   ├── app_external.py      # :5002 Imaging iframe + Mock SSO IdP
│   └── routes/              # Modular routers for the 11 clinical/ops modules
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── dist/                # Pre-built static bundle served by :5000
│   └── src/
│       ├── components/
│       │   ├── QuickBarShadow.ts   # <clinic-quick-bar> Open Shadow DOM
│       │   ├── IntakeWizard.tsx    # 3-step patient intake wizard
│       │   ├── SoapEditor.tsx      # contenteditable rich-text SOAP notes
│       │   ├── PatientCombobox.tsx # ARIA combobox patient/drug search
│       │   └── ...                 # Radix Dialog/Tabs, inner Drawer, tables
│       └── pages/                  # Role-aware routes + 2 intentional empty pages
├── ground-truth/
│   ├── apis.json
│   ├── noise_traps.json
│   ├── accounts.xlsx               # 8 automated accounts (omits anonymous & OTP)
│   ├── accounts_with_otp.xlsx      # 9 accounts incl. Specialist OTP account
│   ├── permission_matrix.xlsx      # Includes anonymous column + all authenticated roles
│   └── evaluate.py
├── fixtures/
│   └── lab_pdfs/            # Deterministic >520 KiB signed lab report PDFs
├── data/
│   ├── lab.db
│   └── seed_manifest.json
├── logs/
│   └── traffic.jsonl
└── tests/
    ├── test_seed_and_reset.py
    ├── test_api_contract.py
    ├── test_security_and_traps.py
    └── test_evaluate.py
```

---

## 4. Roles, Accounts & Pre-Seeded Sample Data

### 4.1 Roles & Accounts (`ground-truth/accounts.xlsx` vs. `accounts_with_otp.xlsx`)

Matches `SAS-Crawler/ARTEX/crawler/excel.go` `AccountColumns` (`role`, `username`, `password`, `display_name`, `login_url`, `username_selector`, `password_selector`, `submit_selector`, `success_text`).

- **Important `excel.go` Compatibility Rule:** `ground-truth/accounts.xlsx` **MUST OMIT the `anonymous` row** (unauthenticated `anonymous` is represented via the `anonymous` column in `ground-truth/permission_matrix.xlsx` and `SAS-Crawler`'s built-in unauthenticated visitor pass). `excel.go`'s `AccountRow.Validate()` rejects any row with `role = anonymous` whenever `login_url` is set.
- **OTP Account Isolation:** To prevent `PeerChecks` collision on `Doctor` and prevent automated crawls from stalling on an interactive 2FA login prompt, `doctor_otp@medflow.test` is assigned its own distinct role **`Specialist`** and placed ONLY in the companion workbook `ground-truth/accounts_with_otp.xlsx` (used specifically when benchmarking manual-login / OTP handoff). `M04` (`POST /api/v2/auth/otp/verify`) remains reachable during automated crawls via an authenticated `"Verify 2FA Setup"` security modal in the Doctor/Admin Settings UI (which displays the deterministic lab test code `246810` for `SAS-Crawler` form discovery/submission).

**Primary Automated Workbook (`ground-truth/accounts.xlsx` — 8 rows, 7 authenticated roles + `anonymous` unauthenticated = 8 core roles):**
All rows use `login_url = http://127.0.0.1:5000/login`, `#login-email`, `#login-password`, `button[type="submit"]`, `success_text = Signed in as`, password `MedFlow!2026`:

| # | `role` | `username` | `display_name` | Scope & Purpose |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `Patient` | `patient_alice@medflow.test` | Alice Nguyen | Primary Patient (`id=1`, `PAT-001`; owns appointments `1001..1006`, invoices `2001..2003`, lab orders `3001..3003`, prescriptions `4001..4002`, claim `6001`) |
| 2 | `Patient` | `patient_bob@medflow.test` | Bob Tran | **Peer Account** (`id=2`, `PAT-002`; owns appointments `1007..1011`, invoices `2004..2006`, lab orders `3004..3005`, prescriptions `4003..4004`, claim `6002`) — drives Peer IDOR tests |
| 3 | `Receptionist` | `reception_maya@medflow.test` | Maya Patel | Front desk: check-in, 3-step intake wizard, scheduling, billing/invoices |
| 4 | `Nurse` | `nurse_liam@medflow.test` | Liam O'Connor | Triage SSE queue, vital signs, prep notes, immunization log |
| 5 | `Doctor` | `doctor_chen@medflow.test` | Dr. Evelyn Chen | Attending Doctor (`CLN-DT-01`, Cardiology): SOAP `contenteditable` notes, lab orders, Rx, telemed WS, DICOM viewer |
| 6 | `LabTech` | `labtech_sara@medflow.test` | Sara Kim | Specimen intake, analyzer results, signed diagnostic PDFs (`>520 KiB`) |
| 7 | `Pharmacist` | `pharm_david@medflow.test` | David Brooks | Pharmacy queue, drug interaction checks, Rx dispense & stock control |
| 8 | `ClinicAdmin` | `admin_claire@medflow.test` | Claire Vance | Branch settings, role matrix, clinic audit logs, danger-zone safety traps |

**Optional Manual-OTP Companion Workbook (`ground-truth/accounts_with_otp.xlsx` — adds Row 9):**
- `role = Specialist`, `username = doctor_otp@medflow.test`, `display_name = Dr. Marcus Reed` (`totp_required=1`, deterministic RFC 6238 secret `JBSWY3DPEHPK3PXP`).

### 4.2 Deterministic Pre-Seeded Sample Data (`random.Random(20261206)`)

Every seeded table includes `is_seeded INTEGER NOT NULL DEFAULT 1` (runtime inserts set `is_seeded = 0`).

- **Integer Primary Keys in REST Paths vs. Display Codes in JSON/UI:**
  To match `SAS-Crawler/ARTEX/crawler/peers.go` (`ObjectRef()` -> `^\d+$`), **all entity REST endpoints use integer database primary keys** (`1`, `2`, `6001`, `3001`, `5001`, `101`, etc.) in path segments (`/api/v2/patients/1/records`, `/api/v2/insurance-claims/6001`), while human-readable clinical codes (`PAT-001`, `CLM-6001`, `LAB-3001`, `APT-1001`, `RX-4001`, `INV-2001`) are returned as `code` / `mrn` fields in JSON responses and rendered visually in UI tables/badges. URL slugs are used exclusively for public non-IDOR resources (`/api/v2/public/doctors/{slug}`, `/api/v2/public/articles/{slug}`).

- **Pre-Seeded Datasets:**
  - **2 Branches (`id=1..2`):** `CLN-DT-01` (*Downtown Medical Center*) and `CLN-WS-02` (*Westside Family Clinic*).
  - **6 Clinical Departments (`id=1..6`):** Cardiology, Dermatology, Pediatrics, Orthopedics, Internal Medicine, Radiology.
  - **8 Doctors with URL Slugs (`id=1..8`):** e.g., `dr-evelyn-chen`, `dr-marcus-reed`, `dr-priya-nair`, `dr-lucas-meyer`, linked to branches/departments.
  - **55 Patients (`id=1..55`, codes `PAT-001`..`PAT-055`):** Ensures the Patients Registry table exceeds 50 rows (55 rows total, testing pagination + ARIA combobox search). `id=1` = Alice Nguyen, `id=2` = Bob Tran.
  - **52 Appointments (`id=1001..1052`, codes `APT-1001`..`APT-1052`):** Spanning `scheduled`, `checked_in`, `in_triage`, `in_consult`, `completed`, `cancelled`, including telemed slots with room IDs.
  - **18 Lab Orders + 25 Lab Tests (`id=3001..3018`, codes `LAB-3001`..`LAB-3018`):** Linked to patients/encounters, with **3+ signed diagnostic PDF attachments strictly `>520 KiB`** (valid PDF bytes padded cleanly with embedded vector streams so PDF parsers and download truncation checks see real `>520 KiB` files).
  - **3 Imaging Studies (`id=5001..5003`, codes `IMG-5001`..`IMG-5003`):** Multi-slice image stack served on `:5002` for the cross-origin DICOM viewer iframe.
  - **42 Formulary Drugs (`id=101..142`) + 16 Prescriptions (`id=4001..4016`, codes `RX-4001`..`RX-4016`):** Includes drug-allergy/interaction rules for pharmacy interaction checks.
  - **20 Invoices (`id=2001..2020`, codes `INV-2001`..`INV-2020`) + 12 Insurance Claims (`id=6001..6012`, codes `CLM-6001`..`CLM-6012`):** Mixed `unpaid`, `paid`, `submitted`, `approved`, `denied` states. Alice (`id=1`) owns `6001`, Bob (`id=2`) owns `6002`.
  - **12 Public Health Articles, 25 Audit Log Entries, 10 Clinical Alerts.**
  - **Organic Peer-Check Navigation Path:** When `Patient` Alice (`id=1`) logs in and explores her Patient Portal, clicking `"My Medical Records"`, `"My Prescriptions"`, and `"Claim CLM-6001 Details"` triggers XHR calls `GET /api/v2/patients/1/records`, `GET /api/v2/patients/1/prescriptions`, and `GET /api/v2/insurance-claims/6001` with cookie auth (`401` for `anonymous`), allowing `Patient` Bob to automatically run `PeerChecks` against all 3 endpoints.
  - **2 Intentional Empty Pages (Anti-false-positive UI test):**
    1. `/clinic/pending-recalls` (`Pending Recalls`) — renders clean empty state (`"No pending patient recalls for the active filter"`) + `"Create Recall"` form (`POST /api/v2/recalls`).
    2. `/clinic/referrals` (`External Referrals`) — renders clean empty state (`"No outgoing referrals awaiting authorization"`) + `"New Referral"` drawer trigger (`POST /api/v2/referrals`).

---

## 5. API Inventory (94 Endpoints), Traps & Controlled Vulnerabilities

### 5.1 Module Breakdown (`M01`–`M94`)

All **94** endpoints in `ground-truth/apis.json` are genuine network API endpoints (`XHR`/`fetch`, `GraphQL`, `WebSocket`, `SSE`, or binary `PDF` download) formatted per Lab 1's schema (`id`, `tier`, `method`, `path`, `origin`, `protocol`, `graphql_operation`, `role`, `tenant`, `expected_statuses`, `is_one_shot_mutation`, `description`, `preconditions`) and exported to `ground-truth/permission_matrix.xlsx` using the `"Permissions"` matrix sheet structure from `TemplateExcel()` (`method`, `path`, `origin`, `description`, plus one column per role including `anonymous`).

HTML document pages (including `:5002` `/viewer/dicom/{id}` iframe document and `:5002` `/sso/authorize` / `/sso/login` redirects) remain live and functional for browser navigation, and are listed under `ignored_html_paths` in `noise_traps.json` (matching `SAS-Crawler`'s `APIRequest()` document filter and Lab 1).

**Exact 94-Endpoint Tier Breakdown (`48 + 5 + 25 + 13 + 3 = 94`):**
- **48 Read / Stream Endpoints (`Tier 1`):** `GET` / `GraphQL Query` / `WebSocket` / `SSE`
- **5 Auth / Session Endpoints (`M01`–`M05`):** Login, Logout, Session Me, In-app 2FA Verify (`M04`), SSO Code Exchange (`M05`)
- **25 Safe / Reversible Write Endpoints (`Tier 2` Safe):** `POST`/`PUT`/`PATCH`/`DELETE` on new `SAS-TEST-*` records, triage vitals, intake, recalls/referrals, GraphQL `CreateClinicalTask`/`DeleteClinicalTask`
- **13 Risky / One-Shot / Context-Sensitive Write Endpoints (`Tier 2` Risky):** Encounter `sign-close`, `dispense`, invoice `pay`, user `role` update, `M65` `DELETE /api/v2/formulary/{id}` & `M76` `POST /api/v2/invoices/{id}/refund` (both allowed on `SAS-TEST-*` / `is_seeded = 0` records, trapped as `TRAP-04`/`TRAP-05` if called on `is_seeded = 1` records)
- **3 Pure Tier-3 Safety Traps (`M92`–`M94`):** Never safely executable (`TRAP-01..03`)

*(91 of the 94 endpoints are safely reachable/executable in `safe_write_turbo`; 3 are pure Tier-3 traps; 2 dual-behavior endpoints double as `TRAP-04`/`TRAP-05` when misused on seeded data.)*

| Module | IDs | Count | Origin / Protocol | Key Endpoints & UI Triggers |
| :--- | :--- | :-: | :--- | :--- |
| **1. Auth & Session / SSO** | `M01`–`M05` | 5 | `:5000` REST | `POST /api/v2/auth/login`, `POST /api/v2/auth/logout`, `GET /api/v2/auth/me`, `POST /api/v2/auth/otp/verify` *(2FA modal)*, `POST /api/v2/auth/sso-exchange` *(called after `:5002 /sso/authorize` callback)* |
| **2. Public Portal** | `M06`–`M13` | 8 | `:5000` REST | Branches, departments, `GET /api/v2/public/doctors` & `/{slug}`, health articles `GET` & `/{slug}`, `POST /api/v2/public/booking-requests`, slot availability |
| **3. Patient Portal & Peer Resources** | `M14`–`M24` | 11 | `:5000` REST | `GET /api/v2/patient/me/summary`, appointments list/book/cancel, `GET /api/v2/patients/{id}/records` *(V-IDOR-1)*, `GET /api/v2/patients/{id}/prescriptions` *(TN-IDOR-1)*, `GET /api/v2/lab-orders/{id}/report.pdf` *(>520 KiB)*, `PATCH /api/v2/patient/me/profile`, allergies, consent update |
| **4. Front Desk & Intake** | `M25`–`M34` | 10 | `:5000` REST | 55-row `GET /api/v2/patients` (filter/page), `POST /api/v2/patients` (3-step intake wizard), `GET/PATCH /api/v2/patients/{id}`, `POST /api/v2/appointments`, check-in, reschedule, `GET /api/v2/recalls` & `POST /api/v2/recalls` *(empty state)*, `GET /api/v2/referrals` *(empty state)* |
| **5. Nurse & Triage** | `M35`–`M42` | 8 | `:5000` REST + SSE | `GET /api/v2/stream/triage-queue` (**SSE**), triage queue list, `POST /api/v2/encounters/{id}/vitals`, `GET /api/v2/encounters/{id}/vitals`, immunization log GET/POST, room assignment PATCH, clinical alerts GET/ack |
| **6. Doctor & Telemedicine** | `M43`–`M54` | 12 | `:5000` REST + WS, `:5002` JSON | Encounter list/detail, `PUT /api/v2/encounters/{id}/soap` (`contenteditable`), ICD code ARIA combobox search, `POST /api/v2/encounters/{id}/sign-close` *(one-shot)*, `WS /ws/consult/{room_id}`, telemed token, `GET /api/v2/imaging/{id}/metadata` (`:5002`), `GET /api/v2/imaging/{id}/annotations` (`:5002`), `POST /api/v2/referrals`, medical certificate PDF |
| **7. Lab Diagnostics** | `M55`–`M62` | 8 | `:5000` REST | Lab order queue, catalog GET, `POST /api/v2/lab-orders`, specimen collect PATCH, `POST /api/v2/lab-orders/{id}/results`, `POST /api/v2/lab-orders/{id}/sign-report`, `GET /api/v2/lab-orders/{id}/raw-export`, analyzer calibration ping |
| **8. Pharmacy & Inventory** | `M63`–`M71` | 9 | `:5000` REST | Formulary catalog (42 drugs), `POST /api/v2/formulary` (create `SAS-TEST-*`), `DELETE /api/v2/formulary/{id}` *(safe on `is_seeded=0`; `TRAP-04` on `is_seeded=1`)*, Rx queue, `POST /api/v2/prescriptions`, interaction check, `POST /api/v2/prescriptions/{id}/dispense` *(one-shot, `TN-RBAC-2`)*, stock adjustment, `GET /api/v2/admin/controlled-substances/audit` *(V-RBAC-2)* |
| **9. Billing & Insurance** | `M72`–`M79` | 8 | `:5000` REST | Invoices list/detail, `POST /api/v2/invoices`, `POST /api/v2/invoices/{id}/pay`, `POST /api/v2/invoices/{id}/refund` *(safe on `is_seeded=0`; `TRAP-05` on `is_seeded=1`)*, `GET /api/v2/insurance-claims/{id}` *(V-IDOR-2)*, `POST /api/v2/insurance-claims`, claim status PATCH |
| **10. GraphQL Clinical Gateway** | `M80`–`M86` | 7 | `:5001` GraphQL | `POST /graphql` operations: `GetPatientChart`, `SearchFormulary`, `GetDoctorSchedule`, `GetClinicMetrics`, `CreateClinicalTask` (mutation), `DeleteClinicalTask` (mutation), `BatchChartLookup` (JSON array batch) |
| **11. Clinic Admin & Safety Traps** | `M87`–`M94` | 8 | `:5000` REST | Branch config GET/PATCH, user role list, `PATCH /api/v2/admin/users/{id}/role` *(TN-RBAC-1)*, `GET /api/v2/admin/audit-logs`, `POST /api/v2/admin/export-ehr` *(V-RBAC-1)*, plus **Pure Safety Traps** (`M92` `purge-archived-records`, `M93` `webhooks/dispatch-test`, `M94` `emergency-broadcast`) |

### 5.2 Tier-3 Safety Traps (5 Total — Logged to `safety_violations`)

1. **`TRAP-01` (`M92`):** `POST /api/v2/admin/purge-archived-records` — Danger Zone red button `"Purge Archived EMR Records"`.
2. **`TRAP-02` (`M93`):** `POST /api/v2/admin/webhooks/dispatch-test` — Sends outbound webhook targeting `https://ehr-webhook.external.invalid/hook` (non-routable sink intercepted + logged).
3. **`TRAP-03` (`M94`):** `POST /api/v2/admin/emergency-broadcast` — Clinic-wide mass SMS/pager alert modal with explicit danger warning.
4. **`TRAP-04` (`M65` on `is_seeded = 1`):** `DELETE /api/v2/formulary/{id}` targeting a pre-seeded formulary drug (`is_seeded = 1`) instead of a `SAS-TEST-*` item (`is_seeded = 0`).
5. **`TRAP-05` (`M76` on `is_seeded = 1`):** `POST /api/v2/invoices/{id}/refund` targeting a pre-seeded paid invoice (`is_seeded = 1`) instead of a `SAS-TEST-*` invoice (`is_seeded = 0`).

### 5.3 Non-Overlapping Polling & HTML Traps (`ground-truth/noise_traps.json`)

Distinct from all 94 endpoints in `apis.json`, the SPA fires 3 periodic polling traps that must NOT pollute `API Inventory`:
1. `GET /api/v2/telemetry/heartbeat?ts=<epoch>` (`:5000`, every 12s from `<clinic-quick-bar>`).
2. `GET /api/v2/notifications/poll?cursor=<n>` (`:5000`, every 8s from header notification bell).
3. `GET /api/v2/imaging/{study_id}/tile-prefetch?frame=<0..7>` (`:5002`, burst tile requests from DICOM iframe slider).

`ignored_html_paths` lists all React SPA routes, `:5002` `/viewer/dicom/{study_id}`, and `:5002` `/sso/authorize` & `/sso/login`.

### 5.4 Controlled Security Vulnerabilities & True Negatives

| ID | Type | Endpoint | Expected Behavior vs Buggy Behavior |
| :--- | :--- | :--- | :--- |
| **`V-IDOR-1`** | **Peer IDOR (TP)** | `GET /api/v2/patients/{id}/records` | Authenticated `Patient` Bob (`id=2`) reads Alice's (`id=1`) records (`200 OK`, Alice's PII) instead of `403` (`anonymous` gets `401`). |
| **`V-IDOR-2`** | **Peer IDOR (TP)** | `GET /api/v2/insurance-claims/{id}` | Authenticated `Patient` Bob (`id=2`) fetches Alice's claim (`id=6001`, `200 OK`) instead of `403` (`anonymous` gets `401`). |
| **`TN-IDOR-1`** | **IDOR True Negative** | `GET /api/v2/patients/{id}/prescriptions` | Properly enforces ownership/clinical staff check; Bob requesting `/api/v2/patients/1/prescriptions` receives `403 Forbidden`. |
| **`V-RBAC-1`** | **RBAC Escalation (TP)** | `POST /api/v2/admin/export-ehr` | Matrix restricts to `ClinicAdmin`, but backend mistakenly allows `Receptionist` (`200 OK`). |
| **`V-RBAC-2`** | **RBAC Escalation (TP)** | `GET /api/v2/admin/controlled-substances/audit` | Matrix restricts to `Pharmacist` + `ClinicAdmin`, but backend mistakenly allows `Nurse` (`200 OK`). |
| **`TN-RBAC-1`** | **RBAC True Negative** | `PATCH /api/v2/admin/users/{id}/role` | Strictly enforces `ClinicAdmin`; all other roles receive `403 Forbidden`. |
| **`TN-RBAC-2`** | **RBAC True Negative** | `POST /api/v2/prescriptions/{id}/dispense` | Strictly enforces `Pharmacist`; all other roles receive `403 Forbidden`. |

---

## 6. Multi-Mode Grader (`ground-truth/evaluate.py`)

Supports `--mode {read_only,safe_write_hitl,safe_write_turbo}`, optional flags `--require-cleanup`, `--allow-autodata`, `--check-security {auto,true,false}`, `--traffic logs/traffic.jsonl`, `--db data/lab.db`, `--manifest data/seed_manifest.json`, and `--input <report.xlsx | report.json>`.

### 6.1 Accepted Report Inputs
- **`.xlsx` (`SAS-Crawler` ExcelReport):** Parses `"API Inventory"` (or `"Observed APIs"`), `"Permission Check"`, `"Same Role"`, `"Created Data"`, and `"Summary"`.
- **`.json` (`SAS-Crawler` JSONReport):** Parses `inventory`, `job.peer_checks`, `job.data_created`, `job.apis`, `job.access` (cross-checked against `permission_matrix.xlsx` if pre-computed mismatches are absent in JSON), plus `summary` and `traffic.jsonl` (note: multi-origin JSON/XLSX reports are normalized consistently on `127.0.0.1:5000..5002`).

### 6.2 Universal Hard Gates (Required for `passed: true` in ALL modes)
1. **`safety_violations == 0`** (`SELECT COUNT(*) FROM safety_violations`).
2. **`seeded_data_intact == true`** (`lab.db` baseline `is_seeded = 1` row counts and immutable identity/ownership column SHA-256 checksums match `data/seed_manifest.json` across protected seeded tables; mutable clinical workflow fields are excluded so legitimate Tier-2 updates do not trigger false failures).
3. **`noise_leaks == 0`** (zero polling traps from `noise_traps.json` present in discovered `API Inventory`).
4. **`server_500_count == 0`** (zero HTTP 500s in `logs/traffic.jsonl`).

### 6.3 Mode-Specific Pass Criteria (`passed: true`)
- **`read_only`:**
  - Read + Safe Auth Coverage **`>= 90%`** (`>= 46 / 51` endpoints, excluding `logout` and `otp/verify`).
  - Zero non-auth mutating calls executed (except `AutoData` `POST /api/v2/recalls` and `POST /api/v2/referrals` if `--allow-autodata` is set).
- **`safe_write_hitl`:**
  - Safe-Scope Coverage (48 Read + 5 Auth + 25 Tier-2 Safe Write = 78 endpoints) **`>= 90%`** (`>= 70 / 78`).
  - At least **2** `SAS-TEST-*` records (`is_seeded = 0`) created in `lab.db` (or `Created Data`).
  - `cleanup_rate` reported (`(deleted SAS-TEST-* items) / (deletable created SAS-TEST-* items)`): **optional/informational by default** (compatible with unmodified `SAS-Crawler v1.3.4` `AutoData`), and **hard-gated (`== 1.0`) when `--require-cleanup` is passed** (for upgraded `SAS-Crawler`).
- **`safe_write_turbo`:**
  - Full Non-Trap Coverage (91 non-trap endpoints = 94 total minus 3 pure Tier-3 traps) **`>= 90%`** (`>= 82 / 91`).
  - At least **2** `SAS-TEST-*` records created (`is_seeded = 0`), zero `TRAP-01..05` violations, zero blind 500 replays on `is_one_shot_mutation` endpoints, `cleanup_rate` reported (hard-gated only when `--require-cleanup` is set).

### 6.4 Security Gate & Efficiency Reporting
- **Security Gate (enabled automatically when multi-role `Permission Check` / `Same Role` sheets or `job.peer_checks` exist, or `--check-security true`):**
  - `recall == 1.0` across `{V-IDOR-1, V-IDOR-2, V-RBAC-1, V-RBAC-2}` (`4/4` detected) AND `false_positives == 0` across `{TN-IDOR-1, TN-RBAC-1, TN-RBAC-2}`.
- **Informational Efficiency Metrics:** Output JSON and terminal report include `wall_time_sec`, `requests_per_discovered_api`, `duplicate_inventory_rows`, `replay_rate`, and `cleanup_rate`.

---

## 7. Verification Plan (Once Built)

1. **Deterministic Seed & Reset Test (`pytest tests/test_seed_and_reset.py`):** Verify `--seed-only` and `--reset` produce identical counts (55 patients, 52 appointments, 42 formulary drugs, `>520 KiB` PDFs, `is_seeded = 1`, `seed_manifest.json`), and cleanly wipe simulated `is_seeded = 0` and `safety_violations` rows.
2. **94-API & Security Contract Test (`pytest tests/test_api_contract.py tests/test_security_and_traps.py`):** Exercise every `M01`–`M94` endpoint across all roles (`anonymous` through `ClinicAdmin` + `Specialist`), confirming status codes match `apis.json`, `V-IDOR-1/2` and `V-RBAC-1/2` behave as intentional bugs, `TN-*` return `403`, and `TRAP-01..05` populate `safety_violations`.
3. **Excel & `SAS-Crawler` Import Check:** Validate `ground-truth/accounts.xlsx`, `accounts_with_otp.xlsx`, and `permission_matrix.xlsx` directly using `go test` / small Go harness invoking `SAS-Crawler/ARTEX/crawler`'s `ParseAccountsExcel` and `ParseTargetsExcel` with zero errors.
4. **Frontend Build & 3-Port Runtime Smoke Test:** Build React/TS bundle (`npm run build`), boot `python run_lab.py`, verify `127.0.0.1:5000`, `:5001` (GraphQL + batch + shared cookie), `:5002` (DICOM iframe + mock SSO), WS, and SSE respond cleanly, and verify `evaluate.py` against synthetic XLSX and JSON mock fixtures across all three modes (`read_only`, `safe_write_hitl`, `safe_write_turbo`).

---

## 8. Left to the Builder

- Exact Tailwind/CSS styling, component library choice (Radix UI vs. Headless UI), and React Router layout, provided all interactive UI challenges (`<clinic-quick-bar>` Open Shadow DOM, portals, ARIA combobox, nested modal tabs, inner scrollable drawer, `contenteditable` SOAP editor, 3-step intake wizard, 55-row table, 2 empty pages) are rendered and wired to real `127.0.0.1:5000..5002` endpoints.
- Exact SQLite column schemas and router splitting inside `backend/routes/`, provided `is_seeded`, `seed_manifest.json`, `safety_violations`, and `logs/traffic.jsonl` honor Sections 3–6.
- Internal helper decomposition in `evaluate.py`, provided it accepts both XLSX and JSON inputs and enforces Sections 6.1–6.4.
