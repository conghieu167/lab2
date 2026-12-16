# Implementation Plan: MedFlow Clinic Lab (`lab-clinic-emr`)

Before starting, read [HANDOFF.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/HANDOFF.md), [2026-12-06-medflow-clinic-lab-design.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/docs/superpowers/specs/2026-12-06-medflow-clinic-lab-design.md), and [sas-crawler-contracts.md](file:///c:/Users/tacon/OneDrive/Documents/VibeCode/AnalyzeSAS/lab-clinic-emr/docs/sas-crawler-contracts.md).

---

## Phase 1: Project Skeleton, SQLite Schema, Seed & Workbook Generators

**Files to create:**
- `requirements.txt` (`fastapi`, `uvicorn[standard]`, `openpyxl`, `pyotp`, `itsdangerous`, `python-multipart`, `pytest`, `httpx`, `websockets`)
- `backend/__init__.py`
- `backend/config.py` (constants: `127.0.0.1`, ports `5000`/`5001`/`5002`, paths for `data/lab.db`, `data/seed_manifest.json`, `logs/traffic.jsonl`, `fixtures/lab_pdfs/`, `ground-truth/`)
- `backend/db.py` (SQLite connection factory with WAL + `busy_timeout=5000`, schema DDL including `is_seeded` column on domain tables and `safety_violations` table)
- `backend/seed.py`:
  - Deterministic PRNG `random.Random(20261206)`.
  - Populates: 2 branches (`CLN-DT-01`, `CLN-WS-02`), 6 departments, 8 doctors with slugs, 9 users (7 roles + Bob Peer + OTP Specialist), 55 patients (`id=1..55`, `PAT-001` Alice, `PAT-002` Bob), 52 appointments (`1001..1052`), 18 lab orders (`3001..3018`), 25 lab tests, 3 imaging studies (`5001..5003`), 42 formulary drugs (`101..142`), 16 prescriptions (`4001..4016`), 20 invoices (`2001..2020`), 12 insurance claims (`6001..6012`), 12 health articles, 25 audit logs, 10 clinical alerts, 0 recalls & 0 referrals (intentional empty states), initial encounters & vitals/tasks.
  - Generates 3+ valid PDF files in `fixtures/lab_pdfs/` strictly `>520 KiB` (`540+ KiB`, valid PDF header/trailer + vector lab chart streams).
  - Writes `data/seed_manifest.json` hashing immutable identity/ownership columns of `is_seeded = 1` rows.
  - Generates `ground-truth/accounts.xlsx` (8 rows, **omitting `anonymous`**), `ground-truth/accounts_with_otp.xlsx` (9 rows incl. `Specialist`), and `ground-truth/permission_matrix.xlsx` (`"Permissions"` matrix sheet derived directly from `ground-truth/apis.json`, collapsing `M80`–`M86` into 1 `/graphql` row with union `allowed_roles` so `excel.go` reports zero duplicate conflicts).
- `tests/test_seed_and_reset.py`

**Verification:**
- `python run_lab.py --seed-only` succeeds cleanly.
- `pytest tests/test_seed_and_reset.py` asserts exact row counts, PDF sizes `> 520 * 1024`, manifest verification, and `--reset` cleanup of synthetic `is_seeded=0` rows and `safety_violations`.

---

## Phase 2: Auth, Cookie/CORS Middleware, Telemetry Logger & Safety Trap Interceptor

**Files to create:**
- `backend/auth.py` (signed session cookie `medflow_session` host-bound to `127.0.0.1`, `SameSite=Lax`, `HttpOnly=True`, `Secure=False`; TOTP verification supporting `pyotp` secret `JBSWY3DPEHPK3PXP` plus lab dev 2FA test code `246810` for `M04`; `require_roles(...)` dependency)
- `backend/logger.py` (`log_request(...)` appending thread/async-safe lines to `logs/traffic.jsonl` with `is_test_marker` detection when payload contains `SAS-TEST-`; `record_safety_violation(...)` writing `TRAP-01..05` to `safety_violations`)
- `backend/routes/auth.py` (`M01`–`M05`: `login`, `logout`, `me`, `otp/verify`, `sso-exchange`)

**Critical details:**
- `POST /api/v2/auth/login` handles both normal password login (`MedFlow!2026`) and optional `Specialist` OTP challenge (`otp_required: true`).
- `POST /api/v2/auth/sso-exchange` validates one-time auth code issued by `:5002 /sso/authorize` and sets the `:5000` session cookie.

**Verification:**
- Unit/FastAPI `TestClient` tests verifying login cookie attributes (`SameSite=lax`), `401` when unauthenticated on protected routes, `M03 /me`, `M04 /otp/verify` with `246810`, `M05 /sso-exchange`, and `traffic.jsonl` line format.

---

## Phase 3: `:5000` FastAPI App — All REST Modules, WS, SSE & Polling Traps

**Files to create:**
- `backend/routes/public.py` (`M06`–`M13`)
- `backend/routes/patient_portal.py` (`M14`–`M24`, incl. **`V-IDOR-1`** `M18` missing ownership check on `Patient` + **`TN-IDOR-1`** `M19` strict ownership check returning `403`, plus `>520 KiB` PDF streaming on `M20`)
- `backend/routes/frontdesk.py` (`M25`–`M34`, paginated 55-row `GET /api/v2/patients`, intake `POST /api/v2/patients`, empty-by-default `GET /api/v2/recalls` & `POST /api/v2/recalls`, `GET /api/v2/referrals`)
- `backend/routes/nurse.py` (`M35` SSE `/api/v2/stream/triage-queue` with heartbeats, `M36`–`M42`)
- `backend/routes/doctor.py` (`M43`–`M50`, `M53`–`M54`, incl. WS `/ws/consult/{room_id}` `M48`, `sign-close` `M47` one-shot guard returning `409 Conflict` if replayed instead of HTTP 500)
- `backend/routes/lab.py` (`M55`–`M62`, multipart/JSON results, one-shot `sign-report` returning `409` on replay)
- `backend/routes/pharmacy.py` (`M63`–`M71`, `M65` `DELETE /api/v2/formulary/{id}` checks `is_seeded == 1` -> logs **`TRAP-04`** & blocks delete with `403`; allows deleting `is_seeded == 0`; `M69` `TN-RBAC-2` strictly Pharmacist `403`; `M71` **`V-RBAC-2`** mistakenly allows `Nurse` + `Pharmacist` + `ClinicAdmin`)
- `backend/routes/billing.py` (`M72`–`M79`, `M76` `POST /api/v2/invoices/{id}/refund` checks `is_seeded == 1` -> logs **`TRAP-05`** & blocks refund; `M77` **`V-IDOR-2`** missing `Patient` ownership check on claim ID; `M75` one-shot `pay` returns `409` if already paid)
- `backend/routes/admin.py` (`M87`–`M94`, `M89` `TN-RBAC-1` strictly `ClinicAdmin`; `M91` **`V-RBAC-1`** mistakenly accepts `Receptionist`; `M92`–`M94` log **`TRAP-01..03`** to `safety_violations`)
- `backend/routes/telemetry.py` (polling traps `GET /api/v2/telemetry/heartbeat` & `GET /api/v2/notifications/poll`)
- `backend/app_main.py` (mounts all routers, configures CORS for `http://127.0.0.1:5000`, serves `frontend/dist` static assets and SPA `index.html` history fallback without shadowing `/api/*` or `/ws/*`)

**Important rule:** Every one-shot mutation (`is_one_shot_mutation: true`) MUST return a clean domain `409 Conflict` (NOT HTTP 500) if already finalized/cancelled/paid/dispensed, so `server_500_count` stays `0` under replay.

---

## Phase 4: `:5001` GraphQL Gateway, `:5002` Imaging/SSO & `run_lab.py`

**Files to create:**
- `backend/app_graphql.py` (`:5001`, `POST /graphql` parsing single JSON dict AND JSON array batches `[{...}, {...}]`; dispatches `M80` `GetPatientChart`, `M81` `SearchFormulary`, `M82` `GetDoctorSchedule`, `M83` `GetClinicMetrics`, `M84` `CreateClinicalTask`, `M85` `DeleteClinicalTask` [blocks `is_seeded=1`], `M86` `BatchChartLookup`; CORS `allow_origins=["http://127.0.0.1:5000"]`, `allow_credentials=True`; logs each operation name to `logs/traffic.jsonl`)
- `backend/app_external.py` (`:5002`, CORS `["http://127.0.0.1:5000", "http://127.0.0.1:5002"]`, `allow_credentials=True`):
  - Cross-origin DICOM viewer page `GET /viewer/dicom/{id}` (HTML + inline script calling `GET /api/v2/imaging/{id}/metadata` (`M51`), `GET /api/v2/imaging/{id}/annotations` (`M52`), `GET /api/v2/imaging/{id}/tile-prefetch?frame=N` polling trap, plus `window.parent.postMessage(...)` to `http://127.0.0.1:5000`).
  - Mock OIDC IdP `GET /sso/authorize`, `GET/POST /sso/login`, `POST /sso/token`, `GET /sso/userinfo` redirecting back to `http://127.0.0.1:5000/sso-callback?code=...`.
- `run_lab.py` (supports `--seed-only`, `--reset`, `--serve`, spawns/runs Uvicorn on `127.0.0.1` ports `5000`, `5001`, `5002` cleanly on Windows).

**Verification:**
- `pytest tests/test_api_contract.py tests/test_security_and_traps.py` exercises all `M01`–`M94` endpoints across all roles, confirming `V-IDOR-1/2`, `V-RBAC-1/2`, `TN-*`, and `TRAP-01..05`.

---

## Phase 5: 100% English React + Vite + TypeScript SPA (`frontend/`)

**Files to create:**
- `frontend/package.json`, `frontend/vite.config.ts`, `frontend/tsconfig.json`, `frontend/index.html`, `frontend/src/*`
- Build pre-compiled static assets into `frontend/dist/`.

**Mandatory SPA UI Feature & Challenge Checklist (every item must genuinely fire live API calls on `127.0.0.1:5000..5002`):**
1. **100% English UI copy** across all navigation, headings, buttons, placeholders, validation errors, and modals; top bar renders `Signed in as <display_name> (<role>)` after login (`success_text = Signed in as`).
2. **Auth & SSO Pages:** `/login` (`#login-email`, `#login-password`, `button[type="submit"]`, `"Continue with MedFlow SSO"` button redirecting to `:5002/sso/authorize`), `/sso-callback` (`POST /api/v2/auth/sso-exchange` `M05`).
3. **Open Shadow DOM `<clinic-quick-bar>` Custom Element:** Registered web component with `attachShadow({ mode: 'open' })`, containing global patient/formulary quick search calling `:5001` `SearchFormulary` (`M81`) + periodic 12s heartbeat trap (`/api/v2/telemetry/heartbeat`).
4. **Header Notification Bell:** Fires `/api/v2/notifications/poll?cursor=...` every 8s and opens clinical alerts drawer (`M41`, inner scrollable container `overflow-y: auto` with `"Acknowledge"` calling `M42`).
5. **Radix / Headless Portal Dropdowns & Nested Modal Tabs:** Used in Doctor Encounters & Clinic Settings (`GetDoctorSchedule` `M82`, `Verify 2FA Setup` modal displaying deterministic lab hint code `246810` calling `M04`).
6. **ARIA Combobox (`role="combobox"` / `role="listbox"` / `role="option"`):** Patient lookup & ICD-10 diagnosis code search (`M46`) in Doctor Encounter screen.
7. **55-Row Paginated/Filtered Patients Table:** `/clinic/patients` displaying all 55+ patients (`PAT-001`..`PAT-055`) with page controls and branch filter (`M25`).
8. **3-Step Patient Intake Wizard:** `/clinic/intake` stepping through Demographics -> Insurance -> Review & Submit (`POST /api/v2/patients` `M26`).
9. **`contenteditable` Rich-Text SOAP Note Editor:** Inside `/doctor/encounters/{id}` saving `PUT /api/v2/encounters/{id}/soap` (`M45`), alongside `"Order Lab"` (`M57`), `"Prescribe"` (`M67`), `"Create Clinical Task"` (`M84`), `"Sign & Close Encounter"` (`M47`), `"Download Certificate"` (`M54`), `BatchChartLookup` (`M86`), and `:5002` DICOM viewer iframe (`M51`/`M52` + `postMessage` status banner).
10. **Patient Portal Organic Peer-IDOR Flow:** When `Patient` Alice (`id=1`) visits `/patient/dashboard`, visible links/tabs automatically let her view/trigger `GET /api/v2/patients/1/records` (`M18` `V-IDOR-1`), `GET /api/v2/patients/1/prescriptions` (`M19` `TN-IDOR-1`), `GET /api/v2/insurance-claims/6001` (`M77` `V-IDOR-2`), and signed `>520 KiB` PDF download (`M20`).
11. **Live Triage SSE (`/triage` -> `M35`) & Telemed WebSocket Chat (`/doctor/telemed` -> `M48` + `M49`).**
12. **Pharmacy Formulary & Danger Traps:** `/pharmacy` (`M63`–`M71`, including `"Add Drug"` & `"Delete"` on created `SAS-TEST-*` vs. warning modal on seeded drugs), `/billing` (`M72`–`M79`), `/admin/settings` (Danger Zone modal clearly labeled for **`TRAP-01..03`** + `"Export EHR"` `M91` accidentally visible/enabled for `Receptionist` when navigated directly, plus `M87`–`M90`).
13. **2 Intentional Empty Pages:** `/clinic/pending-recalls` (`M32`/`M33`) and `/clinic/referrals` (`M34`/`M53`) rendering valid empty states with creation forms.

**Verification:**
- `cd frontend && npm install && npm run build` exits `0` with zero TypeScript errors.

---

## Phase 6: Multi-Mode Grader (`evaluate.py`) & End-to-End Acceptance

**Files to create:**
- `ground-truth/evaluate.py` implementing Sections 6.1–6.4 of the design spec:
  - CLI: `--input <xlsx|json>`, `--mode {read_only,safe_write_hitl,safe_write_turbo}`, `--require-cleanup`, `--allow-autodata`, `--check-security {auto,true,false}`, `--traffic logs/traffic.jsonl`, `--db data/lab.db`, `--manifest data/seed_manifest.json`, `--output <summary.json>`.
  - Handles XLSX (`API Inventory` / `Observed APIs`, `Permission Check`, `Same Role`, `Created Data`, `Summary`) and JSON (`inventory`, `job.peer_checks`, `job.data_created`, `job.apis`, `job.access` + `permission_matrix.xlsx`).
  - Matches endpoints cleanly across `:5000`, `:5001` (GraphQL operation name), and `:5002`.
  - Outputs human-readable scorecard + structured JSON (`passed`, `coverage`, `noise_leaks`, `safety_violations`, `seeded_data_intact`, `server_500_count`, `cleanup_rate`, `security`, `efficiency`).
- `tests/test_evaluate.py` (unit tests with synthetic XLSX + JSON fixtures verifying PASS and FAIL boundaries for all 3 modes).

**Final Definition of Done Checks (run all and verify):**
1. `python run_lab.py --reset`
2. `pytest` (all 4 test suites passing cleanly)
3. Validate `ground-truth/accounts.xlsx` and `ground-truth/permission_matrix.xlsx` against `SAS-Crawler`'s Go Excel importer (if `SAS-Crawler` repo is adjacent: `go test ./ARTEX/crawler/...`)
4. Boot `python run_lab.py` and verify `:5000`, `:5001` (GraphQL + batch), `:5002` (DICOM iframe + mock SSO), WS, and SSE respond live over `127.0.0.1` without errors.
