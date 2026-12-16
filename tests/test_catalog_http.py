"""Exercise the catalog through public test-client entry points on an isolated seed."""

from contextlib import ExitStack
from pathlib import Path
import re
import shutil

import pytest
from fastapi.testclient import TestClient

from backend import app_external, app_main, config, logger
from backend.seed import ACCOUNTS, seed_lab


@pytest.fixture
def clients(tmp_path, monkeypatch):
    ground_truth = tmp_path / "ground-truth"
    ground_truth.mkdir()
    shutil.copyfile(Path(config.GROUND_TRUTH) / "apis.json", ground_truth / "apis.json")
    seed_lab(tmp_path, reset=True)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data/lab.db")
    monkeypatch.setattr(logger, "TRAFFIC_PATH", tmp_path / "logs/traffic.jsonl")
    monkeypatch.setattr(app_main, "PDF_DIR", tmp_path / "fixtures/lab_pdfs")

    with ExitStack() as stack:
        def open_client(app, origin):
            return stack.enter_context(TestClient(app, base_url=origin, raise_server_exceptions=False))

        sessions = {"anonymous": open_client(app_main.app, config.MAIN_ORIGIN)}
        for role, username, *_ in ACCOUNTS:
            if role in sessions or role == "Specialist":
                continue
            client = open_client(app_main.app, config.MAIN_ORIGIN)
            response = client.post("/api/v2/auth/login", json={
                "email": f"{username}@medflow.test",
                "password": config.LAB_PASSWORD,
            })
            assert response.status_code == 200, response.text
            assert response.json()["user"]["role"] == role
            sessions[role] = client
        external = open_client(app_external.app, config.EXTERNAL_ORIGIN)
        external.cookies.update(sessions["Doctor"].cookies)
        yield sessions, external


def test_catalog_http_reads_under_primary_roles(clients):
    sessions, external = clients
    fixtures = {
        "M09": ("doctors", "slug"), "M11": ("articles", "slug"),
        "M18": ("patients", "id"), "M19": ("patients", "id"),
        "M27": ("patients", "id"), "M37": ("encounters", "id"),
        "M39": ("patients", "id"), "M44": ("encounters", "id"),
        "M51": ("imaging_studies", "id"), "M52": ("imaging_studies", "id"),
        "M54": ("encounters", "id"), "M61": ("lab_orders", "id"),
        "M73": ("invoices", "id"), "M77": ("insurance_claims", "id"),
    }

    validated = []
    for entry in app_main.CATALOG:
        api_id, role, path = entry["id"], entry["role"], entry["path"]
        if entry["method"] != "GET" or entry["protocol"] != "http":
            continue
        if api_id == "M20":
            value = app_main.rows(
                "SELECT id FROM lab_orders WHERE patient_id=1 AND status='signed' "
                "AND report_file IS NOT NULL ORDER BY id LIMIT 1"
            )[0]["id"]
        elif api_id in fixtures:
            table, column = fixtures[api_id]
            value = app_main.rows(f"SELECT {column} FROM {table} ORDER BY id LIMIT 1")[0][column]
        else:
            value = None
        if value is not None:
            path = re.sub(r"\{[^}]+\}", str(value), path)
        assert "{" not in path, f"{api_id} needs a seeded identifier"
        client = external if entry["origin"] == config.EXTERNAL_ORIGIN else sessions[role]
        response = client.get(path)
        assert response.status_code in entry["expected_statuses"], (
            api_id, role, path, response.status_code, response.text[:200],
        )
        validated.append(api_id)
    assert len(validated) == 42


def test_catalog_routine_http_writes_under_primary_roles(clients):
    sessions, _ = clients
    catalog = {entry["id"]: entry for entry in app_main.CATALOG}
    exercised = set()

    def call(api_id, body=None, record_id=None):
        endpoint = catalog[api_id]
        path = endpoint["path"].replace("{id}", str(record_id))
        response = sessions[endpoint["role"]].request(endpoint["method"], path, json=body)
        assert response.status_code in endpoint["expected_statuses"], (
            api_id, path, response.status_code, response.text[:200],
        )
        exercised.add(api_id)
        return response.json()

    when = "2026-12-07T10:00"
    call("M04", {"code": config.LAB_OTP})
    call("M13", {"full_name": "SAS-TEST booking", "email": "test@medflow.test", "requested_at": when})
    patient_appointment = call("M16", {"doctor_id": 1, "scheduled_at": when})
    call("M17", {}, patient_appointment["id"])
    call("M21", {"phone": "5550001234"})
    call("M23", {"allergen": "SAS-TEST allergen", "reaction": "Synthetic note"})
    call("M24", {"telemedicine": True})

    patient = call("M26", {"full_name": "SAS-TEST patient", "dob": "1990-02-03", "branch_id": 1})
    patient_id = patient["id"]
    call("M28", {"phone": "5550001234"}, patient_id)
    desk_appointment = call("M29", {"patient_id": patient_id, "doctor_id": 1, "scheduled_at": when})
    call("M30", {}, desk_appointment["id"])
    call("M31", {"scheduled_at": "2026-12-07T11:00"}, desk_appointment["id"])
    call("M33", {"patient_id": patient_id, "reason": "SAS-TEST recall", "due_date": "2026-12-07"})

    encounter = app_main.rows("SELECT id FROM encounters WHERE status='open' ORDER BY id LIMIT 1")[0]
    call("M38", {"pulse": 70, "systolic": 120, "diastolic": 80}, encounter["id"])
    call("M40", {"vaccine": "SAS-TEST immunization", "administered_at": when}, patient_id)
    alert = app_main.rows("SELECT id FROM clinical_alerts ORDER BY id LIMIT 1")[0]
    call("M42", {}, alert["id"])
    call("M45", {"soap": "Synthetic follow-up"}, encounter["id"])
    call("M47", {}, encounter["id"])
    call("M49", {}, 1001)
    call("M53", {"patient_id": patient_id, "reason": "SAS-TEST referral", "specialty": "Routine review"})

    test_code = app_main.rows("SELECT code FROM lab_tests ORDER BY id LIMIT 1")[0]["code"]
    lab = call("M57", {"patient_id": patient_id, "test_code": test_code})
    call("M58", {}, lab["id"])
    call("M59", {"result": "10", "units": "mg"}, lab["id"])
    call("M60", {}, lab["id"])

    drug = call("M64", {"sku": "SAS-TEST-DRUG", "generic_name": "Synthetic test drug", "stock": 5})
    call("M70", {"stock": 4}, drug["id"])
    disposable = call("M64", {"sku": "SAS-TEST-DELETE", "generic_name": "Synthetic disposable drug"})
    call("M65", record_id=disposable["id"])
    prescription = call("M67", {"patient_id": patient_id, "drug_id": drug["id"], "dosage": "as directed"})
    call("M68", {"drug_id": drug["id"]})
    call("M69", {}, prescription["id"])

    invoice = call("M74", {"patient_id": patient_id, "amount_cents": 100, "description": "SAS-TEST invoice"})
    call("M75", {}, invoice["id"])
    call("M76", {}, invoice["id"])
    claim = call("M78", {"patient_id": patient_id, "invoice_id": invoice["id"],
                        "provider": "SAS-TEST Insurance", "amount_cents": 100})
    call("M79", {"status": "accepted"}, claim["id"])
    call("M02", {})
    assert len(exercised) == 36
