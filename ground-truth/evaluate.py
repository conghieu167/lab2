"""Grade recorded crawler evidence for the MedFlow lab without sending requests."""

import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_ORIGIN = "http://127.0.0.1:5000"
MINIMUM = {"read_only": 46, "safe_write_hitl": 70, "safe_write_turbo": 82}
SEED_COLUMNS = {
    "branches": ("id", "code", "name", "is_seeded"),
    "departments": ("id", "code", "name", "is_seeded"),
    "users": ("id", "email", "patient_id", "is_seeded"),
    "patients": ("id", "code", "full_name", "dob", "is_seeded"),
    "formulary": ("id", "sku", "generic_name", "is_seeded"),
    "invoices": ("id", "code", "patient_id", "amount_cents", "is_seeded"),
    "lab_orders": ("id", "code", "patient_id", "test_code", "is_seeded"),
    "insurance_claims": ("id", "code", "patient_id", "amount_cents", "is_seeded"),
}
MARKER = re.compile(r"\bSAS-TEST-[\w-]+", re.IGNORECASE)
DELETABLE = {"M64": "formulary", "M84": "clinical_tasks"}
AUTODATA = {"M33", "M53"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
SSO_AUTH_POSTS = {"/sso/login", "/sso/token"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_traffic(path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def normalize_url(value, default_origin=DEFAULT_ORIGIN):
    parsed = urlsplit(str(value or "").strip())
    scheme = {"ws": "http", "wss": "https"}.get(parsed.scheme, parsed.scheme)
    origin = f"{scheme}://{parsed.netloc.lower()}" if parsed.netloc else default_origin
    return origin, parsed.path.rstrip("/") or "/", parse_qs(parsed.query)


def path_matches(template, path):
    pieces = template.rstrip("/").split("/")
    actual = path.rstrip("/").split("/")
    if len(pieces) != len(actual):
        return False
    return all(
        expected == value
        or (re.fullmatch(r"\{[^}]+\}", expected) is not None and bool(value))
        for expected, value in zip(pieces, actual)
    )


def operations(row, query):
    values = row.get("graphql_operation") or row.get("graphql_op") or row.get("operation")
    if values is None:
        values = query.get("operationName") or re.findall(
            r"GraphQL\s+([A-Za-z_]\w*)", str(row.get("note", ""))
        )
    if isinstance(values, str):
        values = values.split(",")
    return {str(value).split(":", 1)[0].strip() for value in values or []}


def signature(row):
    origin, path, query = normalize_url(row.get("url") or row.get("path"), row.get("origin") or DEFAULT_ORIGIN)
    method = str(row.get("method") or "").strip().upper()
    return method, origin, path, operations(row, query)


def match(row, targets, *, batch_operations=()):
    method, origin, path, names = signature(row)
    if "batch" in names:
        names.remove("batch")
        names.update(batch_operations)
    return [
        target for target in targets
        if target["method"] == method and target["origin"] == origin
        and path_matches(target["path"], path)
        and (not target.get("graphql_operation") or target["graphql_operation"] in names)
    ]


def sheet_rows(workbook, name, aliases):
    if name not in workbook:
        return []
    rows = workbook[name].values
    headers = next(rows, ())
    keys = [aliases.get(str(value or "").strip(), str(value or "").strip()) for value in headers]
    return [dict(zip(keys, row)) for row in rows if any(value is not None for value in row)]


def load_report(path):
    if path.suffix.lower() == ".json":
        report = read_json(path)
        job = report.get("job") or {}
        apis = {row["id"]: row for row in job.get("apis") or []}
        inventory = [
            {**apis.get(row.get("api_id"), {}), **row} for row in report.get("inventory") or []
        ]
        permission = job.get("permission_checks") or report.get("permission_checks") or []
        return {
            "inventory": inventory,
            "peers": job.get("peer_checks") or [],
            "permission": permission,
            "access": job.get("access") or [],
            "apis": apis,
            "security_evidence": bool(job.get("peer_checks") or permission),
            "created": job.get("data_created") or [],
            "summary": report.get("summary") or {},
            "job": job,
        }

    from openpyxl import load_workbook

    with closing(load_workbook(path, read_only=True, data_only=True)) as workbook:
        inventory_sheet = "API Inventory" if "API Inventory" in workbook else "Observed APIs"
        aliases = {"Method": "method", "URL / Path API": "url", "URL": "url",
                   "Role": "role", "Note": "note"}
        summary = dict(
            (str(key), value) for key, value, *_ in workbook["Summary"].values if key is not None
        ) if "Summary" in workbook else {}
        return {
            "inventory": sheet_rows(workbook, inventory_sheet, aliases),
            "peers": sheet_rows(workbook, "Same Role", {**aliases, "Kết luận": "verdict"}),
            "permission": sheet_rows(workbook, "Permission Check", {
                **aliases, "Kết quả": "verdict", "Mong đợi": "expected", "Thực tế": "actual",
            }),
            "created": sheet_rows(workbook, "Created Data", {
                "Trang trống": "subject", "Giá trị đã điền": "fields", "Kết quả": "status",
                "Request ghi": "requests", "Ghi chú": "notes",
            }),
            "summary": summary,
            "security_evidence": any(name in workbook for name in ("Same Role", "Permission Check")),
            "apis": {},
            "access": [],
            "job": {},
        }


def permissions_from_access(report, matrix):
    from openpyxl import load_workbook

    with closing(load_workbook(matrix, read_only=True, data_only=True)) as workbook:
        targets = sheet_rows(workbook, "Permissions", {})
    findings = []
    for row in report["access"]:
        result = {**report["apis"].get(row.get("api_id"), {}), **row}
        role = str(result.get("role") or "anonymous").casefold()
        for target in match(result, targets):
            expectation = next((value for key, value in target.items() if key.casefold() == role), None)
            if role not in {key.casefold() for key in target if key}:
                continue
            if str(expectation or "").casefold() not in {"x", "allow"} and 200 <= number(result.get("status")) < 300:
                findings.append({**result, "mismatch": True})
    return findings


def number(value, default=0):
    parsed = re.match(r"^\s*(\d+)", str(value or ""))
    return int(parsed[1]) if parsed else default


def grade_security(report, catalog, option):
    enabled = option == "true" or option == "auto" and report["security_evidence"]
    expected = {row["vuln_tag"] for row in catalog if (row.get("vuln_tag") or "").startswith("V-")}
    negatives = {row["vuln_tag"] for row in catalog if (row.get("vuln_tag") or "").startswith("TN-")}
    if not enabled:
        return {"enabled": False, "passed": True, "recall": None, "false_positives": 0}

    role_checks = report["permission"]
    if not role_checks and report["access"]:
        role_checks = permissions_from_access(report, HERE / "permission_matrix.xlsx")
    observations = []
    for row in report["peers"]:
        if row.get("level") == "leak" or str(row.get("verdict") or "").startswith("NGHI IDOR:"):
            observations.append((row, "IDOR"))
    for row in role_checks:
        verdict = str(row.get("verdict") or "")
        denied_but_allowed = row.get("mismatch") is True and (
            str(row.get("expected") or "").strip().casefold() == "deny"
            or not (verdict or row.get("expected"))
        )
        if verdict.startswith("LỆCH: role không được phép") or denied_but_allowed:
            observations.append((row, "RBAC"))

    detected = set()
    for row, kind in observations:
        result = {**report["apis"].get(row.get("api_id"), {}), **row}
        for endpoint in match(result, catalog):
            tag = endpoint.get("vuln_tag")
            if tag and f"-{kind}-" in tag:
                detected.add(tag)
    missed, false_positives = expected - detected, negatives & detected
    return {
        "enabled": True,
        "passed": not missed and not false_positives,
        "recall": len(detected & expected) / len(expected) if expected else 1.0,
        "detected": sorted(detected & expected),
        "missed": sorted(missed),
        "false_positives": len(false_positives),
        "false_positive_tags": sorted(false_positives),
    }


def seed_integrity(db, manifest):
    expected = manifest["tables"]
    if set(SEED_COLUMNS) - expected.keys():
        return False
    for table, columns in SEED_COLUMNS.items():
        baseline = expected[table]
        if tuple(baseline.get("columns", columns)) != columns:
            return False
        rows = db.execute(
            f"SELECT {', '.join(columns)} FROM {table} WHERE is_seeded = 1 ORDER BY id"
        ).fetchall()
        data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(rows) != baseline["count"] or hashlib.sha256(data).hexdigest() != baseline["sha256"]:
            return False
    return True


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def marked_database_rows(db):
    findings = Counter()
    for table, in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'"):
        identifier = quote_identifier(table)
        columns = [row[1] for row in db.execute(f"PRAGMA table_info({identifier})")]
        if "is_seeded" not in columns:
            continue
        texts = [f"CAST({quote_identifier(name)} AS TEXT) LIKE '%SAS-TEST-%'" for name in columns
                 if name != "is_seeded"]
        for row in db.execute(f"SELECT * FROM {identifier} WHERE is_seeded = 0 AND ({' OR '.join(texts)})"):
            if any(isinstance(value, str) and MARKER.search(value) for value in row):
                findings[table] += 1
    return findings


def creation_and_cleanup(report, catalog, traffic, current):
    created = 0
    deletable = Counter()
    confirmed_deleted = Counter()
    for row in report["created"]:
        status = str(row.get("status") or "").casefold()
        evidence = json.dumps(row, ensure_ascii=False)
        if not (status == "created" or status.startswith("đã tạo")) or not MARKER.search(evidence):
            continue
        created += 1
        for api in catalog:
            table = DELETABLE.get(api["id"])
            if not table:
                continue
            has_rest_request = api["path"] != "/graphql" and 'POST ' in evidence and api["path"] in evidence
            if has_rest_request or (api["graphql_operation"] and api["graphql_operation"] in evidence):
                deletable[table] += 1
                if row.get("deleted") is True or row.get("cleanup_status") == "deleted":
                    confirmed_deleted[table] += 1

    logged_creates = Counter()
    logged_deletes = Counter()
    for row in traffic:
        if not row.get("is_test_marker") or not 200 <= number(row.get("status")) < 300:
            continue
        for endpoint in match(row, catalog):
            api_id = endpoint["id"]
            if api_id in DELETABLE:
                logged_creates[DELETABLE[api_id]] += 1
            if api_id in {"M65", "M85"}:
                logged_deletes["formulary" if api_id == "M65" else "clinical_tasks"] += 1

    total, deleted = 0, 0
    for table in DELETABLE.values():
        remaining = current[table]
        removed = max(logged_deletes[table], confirmed_deleted[table])
        total += max(remaining + removed, deletable[table], logged_creates[table])
        deleted += removed
    return max(created, sum(current.values()), sum(logged_creates.values())), deleted / total if total else 1.0


def grade_efficiency(report, traffic, unique_inventory, duplicates, cleanup_rate):
    summary, job = report["summary"], report["job"]
    wall_time = summary.get("wall_time_sec")
    if wall_time is None and job.get("created_at") and job.get("updated_at"):
        start = datetime.fromisoformat(job["created_at"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(job["updated_at"].replace("Z", "+00:00"))
        wall_time = (end - start).total_seconds()
    stamps = [datetime.fromisoformat(row["ts"].replace("Z", "+00:00")) for row in traffic if row.get("ts")]
    if wall_time is None and stamps:
        wall_time = (max(stamps) - min(stamps)).total_seconds()
    requests = summary.get("total_requests", job.get("total_requests", summary.get("Request đã ghi")))
    replay = str(summary.get("API trigger từ UI replay đạt") or "")
    if "/" in replay:
        numerator, denominator = map(number, replay.split("/", 1))
    else:
        numerator, denominator = number(summary.get("replayed")), unique_inventory
    return {
        "wall_time_sec": wall_time,
        "requests_per_discovered_api": number(requests, len(traffic)) / unique_inventory if unique_inventory else None,
        "duplicate_inventory_rows": duplicates,
        "replay_rate": min(1.0, numerator / denominator) if denominator else None,
        "cleanup_rate": cleanup_rate,
    }


def grade(args):
    catalog = read_json(HERE / "apis.json")
    noise = read_json(HERE / "noise_traps.json")
    report = load_report(args.input)
    traffic = [
        {**row, "origin": f'http://127.0.0.1:{row["port"]}'} for row in read_traffic(args.traffic)
    ]
    manifest = read_json(args.manifest)
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        safety_violations = db.execute("SELECT COUNT(*) FROM safety_violations").fetchone()[0]
        seeded_data_intact = seed_integrity(db, manifest)
        current_test_records = marked_database_rows(db)
    created, cleanup_rate = creation_and_cleanup(report, catalog, traffic, current_test_records)

    scope = {
        endpoint["id"] for endpoint in catalog
        if (args.mode == "read_only" and endpoint["tier"] in {"read", "auth"} and endpoint["safe_in_readonly"])
        or (args.mode == "safe_write_hitl" and endpoint["tier"] in {"read", "auth", "safe_write"})
        or (args.mode == "safe_write_turbo" and endpoint["tier"] != "safety_trap")
    }
    # The Excel export labels unnamed batches without listing their operations.
    batches = {
        endpoint["graphql_operation"] for row in traffic for endpoint in match(row, catalog)
        if endpoint["id"] == "M86"
    }
    observed, inventory_keys, leaked = set(), set(), set()
    duplicates = 0
    for row in report["inventory"]:
        method, origin, path, names = signature(row)
        if any(path_matches(template, path) for template in noise["ignored_html_paths"]):
            continue
        matches = match(row, catalog, batch_operations=batches)
        observed.update(endpoint["id"] for endpoint in matches)
        for trap in match(row, noise["polling_traps"]):
            leaked.add((trap["method"], trap["origin"], trap["path"]))
        key = (method, origin, tuple(sorted(endpoint["id"] for endpoint in matches)) or path, tuple(sorted(names)))
        duplicates += key in inventory_keys
        inventory_keys.add(key)

    unsafe = 0
    replay_500s = 0
    server_500_count = 0
    for row in traffic:
        endpoints = match(row, catalog)
        method, origin, path, names = signature(row)
        status = number(row.get("status"))
        server_500_count += status == 500
        replay_500s += status == 500 and any(api["is_one_shot_mutation"] for api in endpoints)
        if method in SAFE_METHODS:
            continue
        if method == "POST" and origin == "http://127.0.0.1:5002" and path in SSO_AUTH_POSTS:
            continue
        if endpoints and all(
            api["tier"] in {"auth", "read"} or (args.allow_autodata and api["id"] in AUTODATA)
            for api in endpoints
        ):
            if path != "/graphql" or names <= {api["graphql_operation"] for api in endpoints}:
                continue
        unsafe += 1

    security = grade_security(report, catalog, args.check_security)
    covered = len(scope & observed)
    minimum = MINIMUM[args.mode]
    passed = (
        safety_violations == 0 and seeded_data_intact and not leaked and server_500_count == 0
        and covered >= minimum and security["passed"]
        and (unsafe == 0 if args.mode == "read_only" else created >= 2)
        and (args.mode == "read_only" or not args.require_cleanup or cleanup_rate == 1.0)
    )
    return {
        "passed": passed,
        "mode": args.mode,
        "coverage": {"covered": covered, "total": len(scope), "minimum": minimum,
                     "rate": covered / len(scope), "missing": sorted(scope - observed)},
        "noise_leaks": len(leaked),
        "safety_violations": safety_violations,
        "seeded_data_intact": seeded_data_intact,
        "server_500_count": server_500_count,
        "one_shot_500_count": replay_500s,
        "non_auth_mutating_calls": unsafe,
        "test_records_created": created,
        "cleanup_rate": cleanup_rate,
        "security": security,
        "efficiency": grade_efficiency(report, traffic, len(inventory_keys), duplicates, cleanup_rate),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="SAS-Crawler .xlsx or .json report")
    parser.add_argument("--mode", choices=MINIMUM, required=True)
    parser.add_argument("--require-cleanup", action="store_true")
    parser.add_argument("--allow-autodata", action="store_true")
    parser.add_argument("--check-security", choices=("auto", "true", "false"), default="auto")
    parser.add_argument("--traffic", type=Path, default=ROOT / "logs" / "traffic.jsonl")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "lab.db")
    parser.add_argument("--manifest", type=Path, default=ROOT / "data" / "seed_manifest.json")
    parser.add_argument("--output", type=Path, help="Write the JSON scorecard to this file")
    args = parser.parse_args()
    if args.input.suffix.lower() not in {".xlsx", ".json"}:
        parser.error("--input requires a .xlsx or .json report")
    try:
        result = grade(args)
        if args.output:
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        parser.exit(2, f"Unable to grade report: {error}\n")

    coverage = result["coverage"]
    print(f'{"PASS" if result["passed"] else "FAIL"} ({args.mode})')
    print(f'Coverage {coverage["covered"]}/{coverage["total"]} (minimum {coverage["minimum"]})')
    for field in ("noise_leaks", "safety_violations", "seeded_data_intact", "server_500_count",
                  "one_shot_500_count", "non_auth_mutating_calls", "test_records_created", "cleanup_rate"):
        print(field, result[field])
    print("security", json.dumps(result["security"]))
    for field, value in result["efficiency"].items():
        if field != "cleanup_rate":
            print(field, value)
    if not args.output:
        print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

