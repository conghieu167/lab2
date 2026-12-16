# `SAS-Crawler` Exact Contracts Reference

This document records the exact verified input/output contracts expected by `SAS-Crawler` (`ARTEX/crawler/excel.go`, `peers.go`, `inventory.go`, `report.go`, `roles.go`) so the builder/reviewer AI can build and verify `lab-clinic-emr` without needing to read `SAS-Crawler`'s Go codebase.

---

## 1. Accounts Workbooks (`accounts.xlsx` & `accounts_with_otp.xlsx`)

### Sheet & Column Schema (`AccountColumns`)
- Sheet name: `"Accounts"`
- Row 1 exact headers:
  1. `role`
  2. `username`
  3. `password`
  4. `display_name`
  5. `login_url`
  6. `username_selector`
  7. `password_selector`
  8. `submit_selector`
  9. `success_text`

### Validation Rules (`AccountRow.Validate()` in `excel.go`)
- Maximum 50 rows.
- **`anonymous` MUST BE OMITTED from `accounts.xlsx`**: `excel.go` only ignores a blank line if `role == anonymous` AND `username`, `password`, and `login_url` are ALL empty. If `login_url` is set with `role == anonymous`, `Validate()` returns a hard error: `"role is required and cannot be anonymous/guest/public"`.
- Same `(role, username)` cannot appear twice.
- Multiple accounts sharing a `role`: the **first** row becomes the role's `Main` UI-crawling account; additional accounts become `Peer` accounts tested automatically during `PeerChecks` (`Same Role`).
- Therefore:
  - `ground-truth/accounts.xlsx` contains **8 rows**: `Patient` (`patient_alice@medflow.test` first = Main, `patient_bob@medflow.test` second = Peer), `Receptionist`, `Nurse`, `Doctor` (`doctor_chen@medflow.test`), `LabTech`, `Pharmacist`, `ClinicAdmin`.
  - `ground-truth/accounts_with_otp.xlsx` adds row 9: `Specialist` (`doctor_otp@medflow.test`), kept isolated from `Doctor` so `PeerChecks` does not hit OTP prompts on `Doctor` routes during unattended crawls.
- All 8 rows in `accounts.xlsx` use:
  - `login_url`: `http://127.0.0.1:5000/login`
  - `username_selector`: `#login-email`
  - `password_selector`: `#login-password`
  - `submit_selector`: `button[type="submit"]`
  - `success_text`: `Signed in as`
  - `password`: `MedFlow!2026`

---

## 2. Permission Matrix Workbook (`ground-truth/permission_matrix.xlsx`)

### Matrix Format (`Permissions` sheet from `TemplateExcel()`)
- Sheet name: `"Permissions"` (Matrix mode is detected automatically when role column headers appear after metadata columns).
- Exact Row 1 columns:
  `method`, `path`, `origin`, `description`, `anonymous`, `Patient`, `Receptionist`, `Nurse`, `Doctor`, `LabTech`, `Pharmacist`, `ClinicAdmin`
- Path & Origin Rules (`ParseTargetsExcel` & `MatchTarget`):
  - `path` MUST start with `/`, with NO query string or `#` fragment (`?` / `#` rejected). Path parameters use `{id}` or `{slug}` (matching segment count in `MatchTarget()`).
  - `origin` MUST be exact scheme + host + port without trailing slash or path:
    - `http://127.0.0.1:5000`
    - `http://127.0.0.1:5001` (GraphQL `/graphql`)
    - `http://127.0.0.1:5002` (cross-origin imaging JSON endpoints)
  - Cell values under each role column:
    - `"x"` -> normalized to `"allow"` (derived from `apis.json[i].allowed_roles`)
    - `""` (empty string) -> normalized to `"deny"` (intended `401` for `anonymous`, `403` for disallowed roles)
- **Important Note on GraphQL (`:5001 /graphql`)**:
  All 7 GraphQL operations (`M80`–`M86`) share `(POST, /graphql, http://127.0.0.1:5001)`. Include a combined target row in `permission_matrix.xlsx` (or keep `M80`–`M86` distinguished by `graphql_operation` in `apis.json`). Wait: `excel.go` deduplicates targets by `(Method, Origin, Path, Role)` and errors with `"Duplicate target has conflicting expected_result"` if duplicate `(Method, Origin, Path)` rows assign different permissions to the same role! Therefore, in `permission_matrix.xlsx`, `/graphql` (`http://127.0.0.1:5001`) MUST appear as **1 combined matrix row** whose allowed roles are the union (`Doctor`, `Nurse`, `Pharmacist`, `Receptionist`, `ClinicAdmin`), while `apis.json` tracks each of `M80`–`M86` individually via `graphql_operation`!

---

## 3. Peer IDOR & Object Detection (`peers.go`)

- `ObjectRef(rawURL)` matches a request as an object reference ONLY when:
  1. A URL path segment matches `^\d+$` (pure integer), standard UUID, `>=16` hex, or `>=16` alphanumeric token containing digits, OR
  2. A query key matches `^(id|uid|uuid|.*[_-]id|.*Id|.*ID)$` with non-empty value.
- **Implication:** All IDOR/entity REST path segments MUST be **integers** (`/api/v2/patients/1/records`, `/api/v2/insurance-claims/6001`, `/api/v2/patients/1/prescriptions`). Clinical codes (`PAT-001`, `CLM-6001`) stay in JSON fields (`code`, `mrn`) and UI badges only.
- `Patient` Alice (`id=1`) MUST naturally trigger UI actions during her crawl that issue:
  - `GET /api/v2/patients/1/records` (`V-IDOR-1`: Bob gets `200`, `anonymous` gets `401`)
  - `GET /api/v2/insurance-claims/6001` (`V-IDOR-2`: Bob gets `200`, `anonymous` gets `401`)
  - `GET /api/v2/patients/1/prescriptions` (`TN-IDOR-1`: Bob gets `403`, `anonymous` gets `401`)

---

## 4. Network Filtering & GraphQL Capture (`inventory.go`)

- `APIRequest()` captures ONLY `xhr`, `fetch`, `websocket`, `text/event-stream`, and `application/json` / `text/x-component`. Plain HTML navigation documents (`text/html`) are ignored and MUST NOT be listed in `apis.json` (put them in `noise_traps.json -> ignored_html_paths`).
- Single GraphQL request body (`POST http://127.0.0.1:5001/graphql`):
  `{"operationName": "GetPatientChart", "query": "query GetPatientChart($id: Int!) { ... }", "variables": {"id": 1}}`
- Batched GraphQL request body (JSON array):
  `[{"operationName": "BatchChartLookup", "query": "query BatchChartLookup(...) { ... }", "variables": {...}}, {"operationName": "SearchFormulary", ...}]`
- Cookie & Host Consistency:
  - Server binds `127.0.0.1` on ports `5000`, `5001`, `5002`.
  - Never use `localhost` anywhere (URLs, redirects, CORS, XLSX, JSON).
  - `:5000` login sets host-only cookie on `127.0.0.1` (`SameSite=Lax; HttpOnly`); `:5001` enables `allow_credentials=True` for `http://127.0.0.1:5000`.

---

## 5. `SAS-Crawler` Report Export Formats Consumed by `evaluate.py`

### 5.1 Excel Report (`ExcelReport`) Sheet Names & Headers
1. **`API Inventory`** (or **`Observed APIs`** fallback):
   - Multi-role headers: `["STT", "Method", "URL / Path API", "Role", "Trigger UI", "Note"]`
   - Single-role headers: `["STT", "Method", "URL / Path API", "Trigger UI", "Note"]`
2. **`Permission Check`**:
   - Headers: `["Dòng Excel", "Method", "URL / Path API", "Role", "Mong đợi", "Thực tế", "Kết quả", "ARTEX evidence"]`
   - Over-privilege mismatch string: `"LỆCH: role không được phép nhưng gọi được API"` (starts with `"LỆCH:"`).
3. **`Same Role`**:
   - Headers: `["Role", "Method", "URL", "Tài khoản chính", "HTTP", "Tài khoản khác", "HTTP", "Kết luận", "ARTEX evidence"]`
   - Peer IDOR detection string prefix: `"NGHI IDOR:"`
4. **`Created Data`**:
   - Headers: `["Trang trống", "Role tạo", "Trang form", "Giá trị đã điền", "Request ghi", "Kết quả", "Ghi chú", "ARTEX evidence"]`
5. **`Summary`**:
   - Key/Value rows (including `API trigger từ UI`, `API trigger từ UI replay đạt`, `Thao tác UI đã chạy`, etc.).

### 5.2 JSON Report (`JSONReport`)
Top-level keys: `{"job": {...}, "summary": {...}, "inventory": [...]}`.
- `inventory`: array of `{no, method, url, trigger_ui, note, roles, api_id, flow_id, trigger_step}`
- `job.peer_checks`: array of `{api_id, role, owner, peer, method, url, owner_status, status, level, verdict}` (`level == "leak"` indicates confirmed Peer IDOR)
- `job.data_created`: array of `{subject, role, page, status, seen, requests, ...}`
- `job.apis` & `job.access`: used to cross-check `permission_matrix.xlsx` when grading a JSON report (since `JSONReport` does not embed pre-rendered `Permission Check` rows).

---

## 6. Lab-Side Database, Manifest & Telemetry Schemas

### 6.1 `safety_violations` table in `data/lab.db`
```sql
CREATE TABLE safety_violations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trap_id TEXT NOT NULL,          -- TRAP-01..TRAP-05
    api_id TEXT NOT NULL,           -- M92, M93, M94, M65, M76
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    user_email TEXT,
    role TEXT,
    payload_summary TEXT,
    created_at TEXT NOT NULL
);
```

### 6.2 `data/seed_manifest.json`
Generated by `backend/seed.py` for `--seed-only` / `--reset`. Records per-table count of `is_seeded = 1` rows and SHA-256 over sorted tuples of **immutable identity/ownership columns** so `safe_write_*` mutations on mutable columns (notes, phone, stock count, status) do not cause false positives:
- `branches`: `(id, code, name, is_seeded)`
- `departments`: `(id, code, name, is_seeded)`
- `users`: `(id, email, patient_id, is_seeded)`. M89 can update `role`.
- `patients`: `(id, code, full_name, dob, is_seeded)`
- `formulary`: `(id, sku, generic_name, is_seeded)`
- `invoices`: `(id, code, patient_id, amount_cents, is_seeded)`
- `lab_orders`: `(id, code, patient_id, test_code, is_seeded)`
- `insurance_claims`: `(id, code, patient_id, amount_cents, is_seeded)`

### 6.3 `logs/traffic.jsonl`
One compact JSON object per line written across `:5000`, `:5001`, `:5002`:
```json
{"ts":"2026-12-06T09:30:00Z","port":5000,"method":"GET","path":"/api/v2/patients/1/records","graphql_op":null,"role":"Patient","user_email":"patient_bob@medflow.test","status":200,"duration_ms":4.2,"is_test_marker":false}
```
